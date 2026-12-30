"""Survey a module: put questions to a worker, survive whatever the code under test does to it."""

import contextlib
import json
import queue
import subprocess
import sys
import tempfile
import threading
from collections.abc import Iterable, Iterator
from os import environ
from pathlib import Path

from almost_laws.shapes import SHAPES
from almost_laws.values import merge

HERE = Path(__file__).parent
# Load this very copy of Almost without putting its neighbours in reach of the code under test.
BOOT = """
import importlib.util, sys
here = sys.argv[1]
spec = importlib.util.spec_from_file_location("almost_laws", here + "/__init__.py", submodule_search_locations=[here])
sys.modules["almost_laws"] = package = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package)
from almost_laws.worker import main
main()
"""


class SurveyError(Exception):
    """We could not ask the questions."""


class ImportFailed(SurveyError):
    """The module itself does not import."""


class Lost(Exception):
    """A function has to be left out. The session goes on without it."""

    def __init__(self, name: str, reason: str):
        super().__init__(reason)
        self.name, self.reason = name, reason


class Session:
    """A module, loaded in a worker that is replaced whenever a function breaks it."""

    def __init__(self, module: str, path: Iterable, python: str, patience: float, elsewhere: str, classes: bool = False):
        """`patience` is how many seconds of silence from the worker mean it is stuck.

        `elsewhere` is an empty directory to work in. Two sessions to be compared must share it,
        because functions like `abspath` answer with it.
        """
        self.elsewhere, self.classes = elsewhere, classes
        self.module, self.python, self.patience = module, python, patience
        self.path = [str(Path(p).resolve()) for p in path]
        self.loaded: list[str] = []
        self.failed: dict[str, str] = {}
        self.functions: dict[str, dict] = {}  # every public name, including re-exports
        self.slow: set[str] = set()  # functions that ran out of time at least once
        self.others: set[str] = set()  # names of things that can be called, but that we do not judge

    def again(self) -> "Session":
        """The same module in a fresh process, which remembers nothing of what was asked."""
        return Session(self.module, self.path, self.python, self.patience, self.elsewhere, self.classes)

    def __enter__(self) -> "Session":
        self.errors = tempfile.TemporaryFile("w+")
        self.worker = None
        try:
            self._start()
            self._load()
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *_) -> None:
        self._stop()
        self.errors.close()

    def _stop(self) -> None:
        if self.worker:
            self.worker.kill()
            self.worker.wait()
            with contextlib.suppress(OSError):  # it may have died with half a question unread
                self.worker.stdin.close()

    def _start(self) -> None:
        self._stop()
        variables = {**environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONHASHSEED": "0"}
        try:
            self.worker = subprocess.Popen(
                [self.python, "-c", BOOT, str(HERE)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.errors,
                text=True, cwd=self.elsewhere, env=variables,
            )  # fmt: skip
        except OSError as error:
            raise SurveyError(f"could not start {self.python}: {error}") from error
        self.lines: queue.Queue = queue.Queue()
        threading.Thread(target=_forward, args=(self.worker.stdout, self.lines), daemon=True).start()
        hello, _ = self._exchange({"do": "hello", "path": self.path}, 30)
        if not hello:
            self.errors.seek(0)
            raise SurveyError(f"could not start {self.python}: {self.errors.read().strip()[-2000:]}")
        self.questions = hello["questions"]
        for name in self.loaded:
            reply, _ = self._exchange({"do": "load", "module": name, "classes": self.classes}, self.patience * 6)
            if not reply or "failed" in reply:
                raise SurveyError(f"{name} imported once, but not a second time")

    def _exchange(self, request: dict, patience: float) -> tuple[dict | None, str]:
        """Return the reply, or None and what went wrong."""
        try:
            self.worker.stdin.write(json.dumps(request) + "\n")
            self.worker.stdin.flush()
        except OSError:
            return None, "crashed the process"
        try:
            while line := self.lines.get(timeout=patience):
                reply = json.loads(line)
                if "beat" not in reply:
                    return reply, ""
        except queue.Empty:
            return None, "got stuck"
        except ValueError:
            pass  # it scribbled on our reply
        return None, "crashed the process"

    def ask(self, do: str, names: list[str], **request) -> dict:
        """Raises Lost when one of the functions `names` spoils the question."""
        reply, trouble = self._exchange({"do": do, "names": names, **request}, self.patience)
        if reply is None:
            self._start()
            raise Lost(names[-1], trouble)  # the first has been through this alone already
        self.slow.update(reply["slow"])
        if "dropped" in reply:
            if reply["haunted"]:
                self._start()
            raise Lost(reply["dropped"], reply["reason"])
        return reply

    def files(self) -> dict[str, str]:
        """The source file of each module of the package that was imported."""
        reply, trouble = self._exchange({"do": "files", "package": self.module.partition(".")[0]}, self.patience)
        if reply is None:
            raise SurveyError(f"could not list the files of {self.module}: {trouble}")
        return reply["files"]

    def _load(self) -> None:
        waiting = [self.module]
        while waiting:
            name = waiting.pop(0)
            reply, trouble = self._exchange({"do": "load", "module": name, "classes": self.classes}, self.patience * 6)
            if reply is None:
                self._start()
                reply = {"failed": f"{trouble} when imported"}
            if "failed" in reply:
                if name == self.module:
                    raise ImportFailed(f"could not import {name}: {reply['failed']}")
                self.failed[name] = reply["failed"]
                continue
            if name == self.module and self.path:
                file = Path(reply["file"] or "built in").resolve()
                if not any(file.is_relative_to(p) for p in self.path):
                    raise SurveyError(f"{name} is not in {', '.join(self.path)}. Python found another copy: {file}")
            self.loaded.append(name)
            self.functions.update(reply["functions"])
            self.others.update(reply["others"])
            waiting[:0] = reply["children"]


def _forward(stream, lines: queue.Queue) -> None:
    with stream:
        for line in stream:
            lines.put(line)
    lines.put(None)


def laws(signatures: dict[str, list]) -> Iterator[tuple[str, list[str], tuple[str, ...]]]:
    """Every (shape, functions, kinds of input) worth asking about."""
    for name, accepted in signatures.items():
        for signature in accepted:
            for shape in SHAPES:
                kinds = shape.inputs(tuple(signature))
                if not kinds:
                    continue
                for other in signatures if shape.pair else [None]:
                    if other != name:
                        yield shape.name, [name] if other is None else [name, other], kinds


def survey(
    module: str,
    path: Iterable | None = None,
    tries: int = 1000,
    seed: int = 0,
    patience: float = 10,
    python: str = sys.executable,
) -> dict:
    """Return {"module", "functions", "laws", "skipped", "unjudged"}. `path` is searched before anything installed.

    `skipped` functions misbehaved. `unjudged` ones did not, but no law about them could be tested.
    """
    with tempfile.TemporaryDirectory() as elsewhere, Session(module, path or (), python, patience, elsewhere) as session:
        names = [name for name, about in session.functions.items() if about["first"] == name]
        skipped = {name: f"not imported: {reason}" for name, reason in session.failed.items()}
        signatures, constants, unjudged, found = {}, {}, {}, []
        for name in names:
            try:
                reply = session.ask("audition", [name])
                signatures[name], constants[name] = reply["signatures"], reply["constants"]
                unjudged[name] = reply["reason"] or "no law could be tested on enough inputs"
            except Lost as lost:
                skipped[lost.name] = lost.reason
        for shape, involved, kinds in laws(signatures):
            if skipped.keys().isdisjoint(involved):
                hints = merge(*(constants[name] for name in involved))
                try:
                    reply = session.ask("judge", involved, shape=shape, kinds=kinds, tries=tries, seed=seed, constants=hints)
                    found.append(reply["law"])
                except Lost as lost:
                    skipped[lost.name] = lost.reason
    kept = [law for law in found if law and skipped.keys().isdisjoint(law["functions"])]
    judged = {law["functions"][0] for law in kept} | skipped.keys()
    unjudged = {name: reason for name, reason in unjudged.items() if name not in judged}
    return {"module": module, "functions": names, "laws": kept, "skipped": skipped, "unjudged": unjudged}

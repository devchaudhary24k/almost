"""Runs in its own process: import modules, interrogate their functions.

The parent (survey.py) sends one JSON request per line and gets one JSON reply per line.
It kills this process if it goes quiet, then starts another without the culprit.
"""

import datetime
import decimal
import hashlib
import importlib
import inspect
import itertools
import json
import os
import pkgutil
import re
import sys
import time
import typing

from almost_laws import guard
from almost_laws.answers import show
from almost_laws.feeding import audition, constants, options, parameters, public
from almost_laws.memory import Memory
from almost_laws.methods import methods
from almost_laws.shapes import SHAPES, Shape
from almost_laws.values import KINDS, With, cases, shrink

MIN_EVIDENCE = 30
ENOUGH_TIME = 4  # seconds of answers from one function, for one kind of input
NEARLY = 0.2  # a law that fails more often than this was never a law
HOPELESS = 200  # inputs in a row that say nothing about a law, after which we stop asking
MARKS = {True: "+", False: "-", None: "."}


def status(told: int, broke: int) -> str:
    if told < MIN_EVIDENCE:
        return "unknown"
    return "held" if not broke else "almost" if broke / told <= NEARLY else "broken"


def _verdict(shape: Shape, functions: list, args: tuple) -> bool | None:
    try:
        return shape.check(*functions, *args)
    except (Exception, guard.Slow):
        return None


def _statement(shape: Shape, names: list[str]) -> str:
    short = dict(zip("fg", names, strict=False))
    return re.sub(r"\b[fg](?=\()", lambda m: short[m[0]].rpartition(".")[2], shape.statement)


def _answer(function, args: tuple) -> str | None:
    """What came back, as text. None: too slow, or nothing we can compare."""
    try:
        return show(guard.call(function, *args))
    except guard.Slow:
        return None
    except Exception as error:
        return f"raises {type(error).__name__}"


def _read(args: list[str]) -> tuple:
    def values(*needed, **optional):
        return (*needed, *(With(name, value) for name, value in optional.items()))

    # These are reprs of our own values, from our own parent.
    return eval(f"values({', '.join(args)})", {"values": values, "datetime": datetime, "Decimal": decimal.Decimal})


class Worker:
    """Each public method answers one kind of request."""

    def __init__(self, out: typing.TextIO):
        self.out = out
        self.functions: dict[str, typing.Callable] = {}
        self.first_name: dict[int, str] = {}
        self.last_said = 0.0
        self.memory: Memory | None = None  # of the package before anything was called
        self.leaves_a_mark: set[str] = set()  # functions that change it

    def say(self, message: dict) -> None:
        self.last_said = time.monotonic()
        print(json.dumps(message), file=self.out, flush=True)

    def tidy(self, do: str, names: list[str]) -> None:
        """Undo what these functions did to the package. Checking costs time, so only auditions do it for all."""
        if self.memory and (do in ("audition", "options") or not self.leaves_a_mark.isdisjoint(names)) and self.memory.restore():
            self.leaves_a_mark.update(names)

    def beat(self) -> None:
        if time.monotonic() - self.last_said > 1:
            self.say({"beat": True})

    def hello(self, path: list[str]) -> dict:
        sys.path[:0] = path
        questions = repr([list(cases((kind,), 50, 0, (3, 0.5, "a"))) for kind in KINDS])
        return {"questions": hashlib.sha256(questions.encode()).hexdigest()}

    def load(self, module: str, classes: bool = False) -> dict:
        """Import one module. List its public functions and submodules."""
        guard.forget()
        try:
            with guard.importing():
                loaded = importlib.import_module(module)
        except BaseException as error:  # a script may call sys.exit() when imported
            return {"failed": guard.refusal() or f"{type(error).__name__}: {error}"}
        functions = {}
        for attribute, value, shown in itertools.chain(
            ((n, f, None) for n, f in public(loaded)), self.methods(loaded) if classes else ()
        ):
            name = f"{module}.{attribute}"
            self.functions[name] = value
            functions[name] = {
                "first": self.first_name.setdefault(id(value), name),
                "home": shown is not None or value.__module__ == module or attribute in getattr(loaded, "__all__", ()),
                "source": self.source(value),
                "module": module,
                "shown": shown,
            }
        others = [f"{module}.{a}" for a, value in vars(loaded).items() if callable(value) and f"{module}.{a}" not in functions]
        path = getattr(loaded, "__path__", None)
        found = pkgutil.iter_modules(path, f"{module}.") if path else []
        children = [m.name for m in found if not (last := m.name.rpartition(".")[2]).startswith("_") and last != "tests"]
        return {
            "functions": functions,
            "others": others,
            "children": children,
            "file": getattr(loaded, "__file__", None) or next(iter(path or []), None),
        }

    def methods(self, module) -> typing.Iterator[tuple]:
        """Methods of the classes this very module defines."""
        package = module.__name__.partition(".")[0]
        for name, value in sorted(vars(module).items()):
            if inspect.isclass(value) and not name.startswith("_") and value.__module__ == module.__name__:
                try:
                    yield from methods(value, lambda f: (getattr(f, "__module__", None) or "").partition(".")[0] == package)
                except Exception:
                    continue  # a class that does not like being looked at

    def source(self, function) -> str | None:
        try:
            return hashlib.sha256(inspect.getsource(function).encode()).hexdigest()
        except (OSError, TypeError, SyntaxError):
            return None

    def audition(self, names: list[str], examples: list = ()) -> dict:
        function = self.functions[names[0]]
        signatures, reason = audition(function, self.beat, tuple(examples))
        return {"signatures": signatures, "reason": reason, "constants": constants(function)}

    def options(self, names: list[str], kinds: list[str], examples: list) -> dict:
        function = self.functions[names[0]]
        found = options(function, tuple(kinds), self.beat, tuple(examples))
        return {"options": found, "has": list(parameters(function))}

    def verdicts(self, shape: str, names: list[str], stop: bool, **questions) -> dict:
        """One mark per input. `stop`: give up early on a law that is clearly not one."""
        marks, told, broke = [], 0, 0
        for asked, (_, verdict) in enumerate(self._interrogate(shape, names, stop, **questions), 1):
            marks.append(MARKS[verdict])
            told += verdict is not None
            broke += verdict is False
            # Even if it holds on everything still to come, it fails too often. Nobody will ask how often.
            if stop and broke > NEARLY * (told + questions["tries"] - asked):
                break
        return {"marks": "".join(marks)}

    def _interrogate(self, shape, names, stop, **questions):
        """`questions` are the arguments of `cases`."""
        shape, functions = SHAPE[shape], [self.functions[n] for n in names]
        told = broke = 0
        for asked, args in enumerate(cases(**questions), 1):
            self.beat()
            verdict = _verdict(shape, functions, args)
            yield args, verdict
            told += verdict is not None
            broke += verdict is False
            if stop and verdict is not None and told == MIN_EVIDENCE and broke > told / 2:
                return
            if stop and not told and asked == HOPELESS:
                return

    def judge(self, shape: str, names: list[str], **questions) -> dict:
        """The whole story of one law, for a survey."""
        told = broke = 0
        counterexample = None
        for args, verdict in self._interrogate(shape, names, True, **questions):
            told += verdict is not None
            if verdict is False:
                broke += 1
                counterexample = min(counterexample or args, args, key=lambda a: len(repr(a)))
        if told < MIN_EVIDENCE:
            return {"law": None}
        if counterexample:
            functions = [self.functions[n] for n in names]
            counterexample = shrink(counterexample, lambda a: _verdict(SHAPE[shape], functions, a) is False)
        return {
            "law": {
                "shape": shape,
                "functions": names,
                "kind": ", ".join(dict.fromkeys(questions["kinds"])),
                "statement": _statement(SHAPE[shape], names),
                "status": status(told, broke),
                "told": told,
                "broke": broke,
                "counterexample": counterexample and [repr(a) for a in counterexample],
            }
        }

    def explain(self, shape: str, names: list[str], args: list[str]) -> dict:
        """Check a law on one input, and list every call that took."""
        functions = [self.functions[n] for n in names]
        guard.trace = []
        try:
            verdict = _verdict(SHAPE[shape], functions, _read(args))
            calls = [self._told(functions, names, *entry) for entry in guard.trace]
        finally:
            guard.trace = None
        return {"mark": MARKS[verdict], "calls": calls, "statement": _statement(SHAPE[shape], names)}

    def _told(self, functions, names, function, args, result) -> list[str]:
        given = ", ".join(show(a) or f"<{type(a).__name__}>" for a in args)
        if function in functions:
            asked = f"{names[functions.index(function)].rpartition('.')[2]}({given})"
        else:  # a shape's own helper, which hands back the argument
            asked = f"{given} after the call"
        if isinstance(result, guard.Slow):
            return [asked, "too slow"]
        if isinstance(result, Exception):
            return [asked, f"raises {type(result).__name__}"]
        return [asked, show(result) or f"<{type(result).__name__}>"]

    def answers(self, names: list[str], kinds: list[str], tries: int, seed: int, constants: list, examples: list) -> dict:
        function, found, started = self.functions[names[0]], [], time.monotonic()
        for args in cases(kinds, tries, seed, constants, examples):
            self.beat()
            if time.monotonic() - started > ENOUGH_TIME:
                found.append(None)  # unclear, which never counts as a difference
                continue
            first, second = _answer(function, args), _answer(function, args)
            if first != second and None not in (first, second):
                raise guard.Dropped(function, guard.UNSTEADY)
            found.append(None if second is None else first)
        return {"answers": found}

    def answer(self, names: list[str], args: list[str]) -> dict:
        return {"answer": _answer(self.functions[names[0]], _read(args))}


SHAPE = {shape.name: shape for shape in SHAPES}


def main() -> None:
    # Both ours alone: the code under test may print, or ask for input.
    requests, out = os.fdopen(os.dup(0)), os.fdopen(os.dup(1), "w")
    nothing = os.open(os.devnull, os.O_RDWR)
    os.dup2(nothing, 0)
    os.dup2(nothing, 1)
    for name in [n for n in sys.modules if n.partition(".")[0] == "almost_laws"]:
        del sys.modules[name]  # so that another revision of Almost can be surveyed too
    guard.install()
    worker = Worker(out)
    for line in requests:
        request = json.loads(line)
        names, do = request.get("names", []), request.pop("do")
        if names and not worker.memory:
            worker.memory = Memory(names[0].partition(".")[0])
        try:
            reply = getattr(worker, do)(**request)
        except guard.Dropped as dropped:
            culprits = [n for n in names if worker.functions[n] is dropped.function]
            reply = {"dropped": (culprits or names)[0], "reason": dropped.reason, "haunted": dropped.haunted}
        reply["slow"] = [name for name in names if guard.was_slow(worker.functions[name])]
        worker.tidy(do, names)
        worker.say(reply)
    os._exit(0)  # the code under test may have left threads behind

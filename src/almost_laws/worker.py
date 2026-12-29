"""Runs in its own process: import modules, interrogate their functions.

The parent (survey.py) sends one JSON request per line and gets one JSON reply per line.
It kills this process if it goes quiet, then starts another without the culprit.
"""

import contextlib
import datetime
import functools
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
import types
import typing

from almost_laws import guard
from almost_laws.answers import show
from almost_laws.shapes import SHAPES, Shape
from almost_laws.values import KINDS, cases, same, shrink

MIN_EVIDENCE = 30
NEARLY = 0.2  # a law that fails more often than this was never a law
MAX_SIGNATURES = 3
MARKS = {True: "+", False: "-", None: "."}
FUNCTIONS = (types.FunctionType, type(functools.lru_cache(len)))


def status(told: int, broke: int) -> str:
    if told < MIN_EVIDENCE:
        return "unknown"
    return "held" if not broke else "almost" if broke / told <= NEARLY else "broken"


def public_functions(module_name: str) -> dict[str, types.FunctionType]:
    """Public functions defined in the module or, for a package, in its public submodules."""
    root = importlib.import_module(module_name)
    names = [module_name]
    if hasattr(root, "__path__"):
        found = pkgutil.walk_packages(root.__path__, f"{module_name}.", onerror=lambda _: None)
        names += [m.name for m in found if not any(p.startswith("_") or p == "tests" for p in m.name.split("."))]
    functions, seen = {}, set()
    for name in names:
        try:
            module = importlib.import_module(name)
        except Exception:
            continue  # an optional dependency is missing
        for attribute, value in sorted(vars(module).items()):
            ours = isinstance(value, types.FunctionType) and value.__module__.startswith(module_name.split(".")[0])
            if ours and not attribute.startswith("_") and value not in seen:
                seen.add(value)
                functions[f"{name}.{attribute}"] = value
    return functions


def _hinted(annotation) -> list[str] | None:
    """Kinds an annotation allows, or None when it says nothing we understand."""
    options = typing.get_args(annotation) if typing.get_origin(annotation) in (typing.Union, types.UnionType) else [annotation]
    names = [name for name, kind in KINDS.items() if any(o is kind.type or str(o) == name for o in options)]
    return names or None


def signatures(function, beat: typing.Callable) -> list[tuple[str, ...]]:
    """Work out what to feed a function: from type hints if it has them, by trying things if not."""
    try:
        parameters = inspect.signature(function).parameters.values()
    except (TypeError, ValueError):
        return []
    needed = [p for p in parameters if p.default is p.empty and p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]
    if len(needed) not in (1, 2) or any(p.kind is p.KEYWORD_ONLY and p.default is p.empty for p in parameters):
        return []
    try:
        hints = typing.get_type_hints(function)
    except Exception:
        hints = {}
    options = [_hinted(hints.get(p.name)) or [k for k in KINDS if k != "bool"] for p in needed]
    accepted = []
    for kinds in itertools.product(*options):
        beat()
        answers = []
        for args in cases(kinds, 12, seed=0):
            with contextlib.suppress(Exception, guard.Slow):
                answers.append(guard.call(function, *args))
        steady = len(answers) >= 6 and all(same(a, b) for a, b in zip(answers, _again(function, kinds), strict=False))
        if steady and not all(same(answers[0], a) for a in answers):
            accepted.append((-len(answers), len(accepted), kinds))
    return [kinds for *_, kinds in sorted(accepted)[:MAX_SIGNATURES]]


def _again(function, kinds):
    for args in cases(kinds, 12, seed=0):
        with contextlib.suppress(Exception, guard.Slow):
            yield guard.call(function, *args)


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
    return tuple(eval(text, {"datetime": datetime}) for text in args)  # reprs of our own values, from our own parent


class Worker:
    """Each public method answers one kind of request."""

    def __init__(self, out: typing.TextIO):
        self.out = out
        self.functions: dict[str, typing.Callable] = {}
        self.first_name: dict[int, str] = {}
        self.last_said = 0.0

    def say(self, message: dict) -> None:
        self.last_said = time.monotonic()
        print(json.dumps(message), file=self.out, flush=True)

    def beat(self) -> None:
        if time.monotonic() - self.last_said > 1:
            self.say({"beat": True})

    def hello(self, path: list[str]) -> dict:
        sys.path[:0] = path
        questions = repr([list(cases((kind,), 50, 0)) for kind in KINDS])
        return {"questions": hashlib.sha256(questions.encode()).hexdigest()}

    def load(self, module: str) -> dict:
        """Import one module. List its public functions and submodules."""
        guard.forget()
        try:
            with guard.importing():
                loaded = importlib.import_module(module)
        except BaseException as error:  # a script may call sys.exit() when imported
            return {"failed": guard.refusal() or f"{type(error).__name__}: {error}"}
        package, functions = module.partition(".")[0], {}
        for attribute, value in sorted(vars(loaded).items()):
            if attribute.startswith("_") or not isinstance(value, FUNCTIONS) or not value.__module__:
                continue
            if value.__module__ == package or value.__module__.startswith(f"{package}."):
                name = f"{module}.{attribute}"
                self.functions[name] = value
                functions[name] = {
                    "first": self.first_name.setdefault(id(value), name),
                    "home": value.__module__ == module,
                    "source": self.source(value),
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

    def source(self, function) -> str | None:
        try:
            return hashlib.sha256(inspect.getsource(function).encode()).hexdigest()
        except (OSError, TypeError, SyntaxError):
            return None

    def audition(self, names: list[str]) -> dict:
        return {"signatures": signatures(self.functions[names[0]], self.beat)}

    def verdicts(self, shape: str, names: list[str], kind: str, tries: int, seed: int, stop: bool) -> dict:
        """One mark per input. `stop`: give up early on a law that is clearly not one."""
        return {"marks": "".join(MARKS[v] for _, v in self._interrogate(shape, names, kind, tries, seed, stop))}

    def _interrogate(self, shape, names, kind, tries, seed, stop):
        shape, functions = SHAPE[shape], [self.functions[n] for n in names]
        told = broke = 0
        for args in cases((kind,) * shape.takes, tries, seed):
            self.beat()
            verdict = _verdict(shape, functions, args)
            yield args, verdict
            told += verdict is not None
            broke += verdict is False
            if stop and verdict is not None and told == MIN_EVIDENCE and broke > told / 2:
                return

    def judge(self, shape: str, names: list[str], kind: str, tries: int, seed: int) -> dict:
        """The whole story of one law, for a survey."""
        told = broke = 0
        counterexample = None
        for args, verdict in self._interrogate(shape, names, kind, tries, seed, True):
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
                "kind": kind,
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

    def answers(self, names: list[str], kinds: list[str], tries: int, seed: int) -> dict:
        function, found = self.functions[names[0]], []
        for args in cases(tuple(kinds), tries, seed):
            self.beat()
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
        names = request.get("names", [])
        try:
            reply = getattr(worker, request.pop("do"))(**request)
        except guard.Dropped as dropped:
            culprits = [n for n in names if worker.functions[n] is dropped.function]
            reply = {"dropped": (culprits or names)[0], "reason": dropped.reason, "haunted": dropped.haunted}
        worker.say(reply)
    os._exit(0)  # the code under test may have left threads behind

"""Runs in its own process: import the module, interrogate its functions, print JSON lines.

First every function auditions alone, so that one which hangs or reaches outside is
dropped before it can be paired with an innocent one. The parent (survey.py) kills
this process if it goes quiet, then restarts it without the culprit.
"""

import contextlib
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
from almost_laws.shapes import SHAPES, Shape
from almost_laws.values import KINDS, cases, same, shrink

MIN_EVIDENCE = 30
NEARLY = 0.2  # a law that fails more often than this was never a law
MAX_SIGNATURES = 3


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


def judge(shape: Shape, functions: list, kinds: tuple[str, ...], tries: int, seed: int, beat: typing.Callable) -> dict | None:
    told = broke = 0
    counterexample = None
    for args in cases(kinds, tries, seed):
        beat()
        verdict = _verdict(shape, functions, args)
        if verdict is None:
            continue
        told += 1
        if not verdict:
            broke += 1
            counterexample = min(counterexample or args, args, key=lambda a: len(repr(a)))
        if told == MIN_EVIDENCE and broke > told / 2:
            break
    if told < MIN_EVIDENCE:
        return None
    status = "held" if not broke else "almost" if broke / told <= NEARLY else "broken"
    if counterexample:
        counterexample = shrink(counterexample, lambda a: _verdict(shape, functions, a) is False)
    return {
        "status": status,
        "told": told,
        "broke": broke,
        "counterexample": counterexample and [repr(a) for a in counterexample],
    }


def _statement(shape: Shape, name: str, other: str | None) -> str:
    names = {"f": name, "g": other}
    return re.sub(r"\b[fg](?=\()", lambda m: names[m[0]].rpartition(".")[2], shape.statement)


class Worker:
    def __init__(self, request: dict, out: typing.TextIO):
        self.request, self.out = request, out
        self.functions = public_functions(request["module"])
        self.skipped = set(request["skipped"])
        self.cast = {name: [tuple(s) for s in signatures] for name, signatures in request["cast"].items()}
        self.last_said = 0.0

    def say(self, **message) -> None:
        self.last_said = time.monotonic()
        print(json.dumps(message), file=self.out, flush=True)

    def beat(self) -> None:
        if time.monotonic() - self.last_said > 1:
            self.say(beat=True)

    def drop(self, name: str, reason: str) -> None:
        self.skipped.add(name)
        self.say(skipped=name, reason=reason)

    def run(self) -> None:
        self.say(functions=list(self.functions))
        for name, function in self.functions.items():
            if name in self.skipped or name in self.cast:
                continue
            self.say(blame=name)
            try:
                self.cast[name] = signatures(function, self.beat)
                self.say(cast=name, signatures=self.cast[name])
            except guard.Dropped as dropped:
                self.drop(name, dropped.reason)
        for name in self.cast:
            if name not in self.skipped and name not in self.request["finished"]:
                self.interrogate(name)
                self.say(finished=name)
        self.say(done=True)

    def interrogate(self, name: str) -> None:
        for signature in self.cast[name]:
            for shape in SHAPES:
                fits = shape.arity == len(signature) and len(set(signature)) == 1
                if not fits or (shape.kinds and signature[0] not in shape.kinds):
                    continue
                for other in list(self.cast) if shape.pair else [None]:
                    if other == name or other in self.skipped:
                        continue
                    involved = [name] if other is None else [name, other]
                    self.say(blame=involved[-1])
                    functions = [self.functions[n] for n in involved]
                    kinds = signature[:1] * shape.takes
                    try:
                        verdict = judge(shape, functions, kinds, self.request["tries"], self.request["seed"], self.beat)
                    except guard.Dropped as dropped:
                        culprit = other if other and dropped.function is self.functions[other] else name
                        self.drop(culprit, dropped.reason)
                        if culprit == name:
                            return
                        continue
                    if verdict:
                        statement = _statement(shape, name, other)
                        self.say(
                            law={
                                "shape": shape.name,
                                "functions": involved,
                                "kind": signature[0],
                                "statement": statement,
                                **verdict,
                            }
                        )


def main() -> None:
    request = json.loads(sys.argv[1])
    sys.path[:0] = request["path"]
    out = os.fdopen(os.dup(1), "w")  # ours alone: the code under test may print
    os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
    worker = Worker(request, out)
    guard.install()
    worker.run()
    os._exit(0)  # the code under test may have left threads behind


if __name__ == "__main__":
    main()

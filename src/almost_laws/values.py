"""Inputs: how to make them, compare them, and shrink them.

Every value comes from a fixed seed. Two versions of a library are always asked
the same questions, so a law that changed did so because the code changed.
"""

import math
import random
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

ALPHABET = "abcxyzABCXYZ019 _-./:,\t\nßéİ"


@dataclass(frozen=True)
class Kind:
    name: str
    type: type
    nasty: tuple
    make: Callable[[random.Random], Any]


def _int(rng):
    return rng.randint(-10, 10) if rng.random() < 0.5 else rng.randint(-10_000, 10_000)


def _str(rng):
    return "".join(rng.choice(ALPHABET) for _ in range(rng.randint(0, 8)))


def _bytes(rng):
    return _str(rng).encode() if rng.random() < 0.5 else rng.randbytes(rng.randint(0, 8))


def _list(item):
    return lambda rng: [item(rng) for _ in range(rng.randint(0, 6))]


KINDS = {
    kind.name: kind
    for kind in [
        Kind("bool", bool, (False, True), lambda rng: rng.random() < 0.5),
        Kind("int", int, (0, 1, -1, 2, 10, 255, 1000), _int),
        Kind(
            "float",
            float,
            (0.0, 1.0, -1.0, 0.5, 2.675, 1e-9, 1e9),
            lambda rng: round(rng.uniform(-1000, 1000), rng.randint(0, 6)),
        ),
        Kind("str", str, ("", " ", "a", "A", "0", "ß", "a b", "a-b", "a.b", "a/b", "\n"), _str),
        Kind("bytes", bytes, (b"", b"\x00", b"a", b"\xff"), _bytes),
        Kind("list[int]", list, ([], [0], [1, 1], [2, 1]), _list(_int)),
        Kind("list[str]", list, ([], [""], ["a", "a"], ["b", "a"]), _list(_str)),
        Kind(
            "dict[str, int]",
            dict,
            ({}, {"": 0}, {"a": 1}),
            lambda rng: {_str(rng): _int(rng) for _ in range(rng.randint(0, 4))},
        ),
        Kind(
            "date",
            date,
            (date(2024, 2, 29), date(2023, 1, 31), date(2023, 12, 31), date(2000, 1, 1)),
            lambda rng: date(1990, 1, 1) + timedelta(days=rng.randint(0, 20_000)),
        ),
    ]
}


def cases(kinds: tuple[str, ...], count: int, seed: int) -> Iterator[tuple]:
    """Yield `count` argument tuples. Repeated arguments are common on purpose: ties break laws."""
    rng = random.Random(f"{seed}:{','.join(kinds)}")
    for _ in range(count):
        args: list = []
        for position, name in enumerate(kinds):
            kind = KINDS[name]
            twins = [args[i] for i in range(position) if kinds[i] == name]
            roll = rng.random()
            if twins and roll < 0.15:
                args.append(rng.choice(twins))
            elif roll < 0.35:
                args.append(rng.choice(kind.nasty))
            else:
                args.append(kind.make(rng))
        yield tuple(args)


def same(a: Any, b: Any) -> bool:
    """Equality that forgives float rounding and treats NaN as equal to itself."""
    if isinstance(a, float) and isinstance(b, float):
        return (math.isnan(a) and math.isnan(b)) or math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9)
    if type(a) is type(b) and isinstance(a, (list, tuple)):
        return len(a) == len(b) and all(map(same, a, b))
    if type(a) is type(b) and isinstance(a, dict):
        return a.keys() == b.keys() and all(same(a[key], b[key]) for key in a)
    return bool(a == b)


def simpler(value: Any) -> Iterator[Any]:
    """Yield values a person would find easier to read than `value`, simplest first."""
    if isinstance(value, bool):
        if value:
            yield False
    elif isinstance(value, (int, float)):
        for candidate in (0, 1, 2, abs(value), int(value / 2), int(value), value - 1 if value > 0 else value + 1):
            candidate = type(value)(candidate)
            if (abs(candidate), candidate < 0) < (abs(value), value < 0):
                yield candidate
    elif isinstance(value, date):
        for candidate in (date(2000, 1, 1), date(2023, value.month, min(value.day, 28)), date(2023, 1, value.day)):
            if abs(candidate - date(2023, 1, 1)) < abs(value - date(2023, 1, 1)):
                yield candidate
    elif isinstance(value, dict):
        for key in value:
            yield {k: v for k, v in value.items() if k != key}
        for key, item in value.items():
            for candidate in simpler(item):
                yield {**value, key: candidate}
    elif isinstance(value, (str, bytes, list)):
        for size in (len(value), len(value) // 2, 1):
            if size:
                for start in range(0, len(value), size):
                    yield value[:start] + value[start + size :]
        plain = {str: ["a", "0", "A"], bytes: [b"a", b"\x00"]}.get(type(value))
        for i, item in enumerate(value):
            if plain is None:
                yield from (value[:i] + [candidate] + value[i + 1 :] for candidate in simpler(item))
                continue
            here = value[i : i + 1]
            better = plain[: plain.index(here)] if here in plain else plain
            yield from (value[:i] + candidate + value[i + 1 :] for candidate in better)


def shrink(args: tuple, still_fails: Callable[[tuple], bool], budget: int = 500) -> tuple:
    """Greedily simplify `args` while the law still fails."""
    improved = True
    while improved:
        improved = False
        for i, value in enumerate(args):
            for candidate in simpler(value):
                if budget <= 0:
                    return args
                budget -= 1
                attempt = args[:i] + (candidate,) + args[i + 1 :]
                if still_fails(attempt):
                    args, improved = attempt, True
                    break
            if improved:
                break
    return args

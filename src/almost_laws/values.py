"""Inputs: how to make them, compare them, and shrink them.

Every value comes from a fixed seed. Two versions of a library are always asked
the same questions, so a law that changed did so because the code changed.
"""

import functools
import itertools
import math
import random
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

ALPHABET = "abcxyzABCXYZ019 _-./:,\t\nßéİ" + "*?[]%&<>\"'+=#~$(){}!;@|\\"
NUMERIC = "0123456789.-"
# The 200 words of Ogden's Basic English that a picture can explain: chosen by somebody else, long ago, for another purpose.
WORDS = """
    angle ant apple arch arm army baby bag ball band basin basket bath bed bee bell berry bird blade board boat bone book
    boot bottle box boy brain brake branch brick bridge brush bucket bulb button cake camera card carriage cart cat chain
    cheese chest chin church circle clock cloud coat collar comb cord cow cup curtain cushion dog door drain drawer dress
    drop ear egg engine eye face farm feather finger fish flag floor fly foot fork fowl frame garden girl glove goat gun
    hair hammer hand hat head heart hook horn horse hospital house island jewel kettle key knee knife knot leaf leg library
    line lip lock map match monkey moon mouth muscle nail neck needle nerve net nose nut office orange oven parcel pen
    pencil picture pig pin pipe plane plate plough pocket pot potato prison pump rail rat receipt ring rod roof root sail
    school scissors screw seed sheep shelf ship shirt shoe skin skirt snake sock spade sponge spoon spring square stamp star
    station stem stick stocking stomach store street sun table tail thread throat thumb ticket toe tongue tooth town train
    tray tree trousers umbrella wall watch wheel whip whistle window wing wire worm
""".split()
LONGEST = 200  # do not build anything longer because of a constant


@dataclass(frozen=True)
class Kind:
    name: str
    type: type
    nasty: tuple
    make: Callable[[random.Random], Any]
    items: tuple[str, ...] = ()  # kinds of what is inside, for containers


@dataclass(frozen=True)
class With:
    """An optional argument to call with. In a list of arguments it reads as `name=value`."""

    name: str
    value: Any

    def __repr__(self) -> str:
        return f"{self.name}={self.value!r}"


def _int(rng):
    roll = rng.random()
    if roll < 0.1:  # where one more changes the number of digits
        return rng.choice((-1, 1)) * (rng.randint(1, 9) * 10 ** rng.randint(1, 4) + rng.randint(-1, 1))
    return rng.randint(-10, 10) if roll < 0.55 else rng.randint(-10_000, 10_000)


def _float(rng):
    """Bugs live just beside round numbers and among very large ones.

    Whatever takes a float takes an int too, and only these functions get huge ones: `range(10**24)` would never return.
    """
    roll, sign = rng.random(), rng.choice((-1, 1))
    if roll < 0.15:
        return sign * (rng.randint(1, 10) * 10.0 ** rng.randint(0, 3) - rng.choice((-1, 1, 1)) * 10.0 ** -rng.randint(1, 8))
    if roll < 0.3:
        return sign * float(f"{rng.uniform(1, 10):.{rng.randint(0, 3)}f}e{rng.choice((rng.randint(-9, 27), rng.randint(3, 15)))}")
    if roll < 0.35:
        return sign * (10 ** rng.randint(3, 40) - rng.randint(0, 1))
    return round(rng.uniform(-1000, 1000), rng.randint(0, 6))


def _decimal(rng):
    return Decimal(str(_float(rng)))


def _timedelta(rng):
    return timedelta(seconds=round(rng.choice((-1, 1)) * 10 ** rng.uniform(-3, 10), rng.randint(0, 6)))


def _str(rng):
    roll = rng.random()
    if roll < 0.1:  # long enough to wrap, truncate or overflow something
        return " ".join("".join(rng.choices(ALPHABET, k=rng.randint(1, 12))) for _ in range(rng.randint(8, 20)))
    if roll < 0.25:
        words = " ".join(rng.choices(WORDS, k=rng.choice((1, 1, 1, 2, 3))))
        return rng.choice((words, words, words.title(), words.upper()))
    return "".join(rng.choices(NUMERIC if roll < 0.35 else ALPHABET, k=rng.randint(0, 8)))


def _bytes(rng):
    return _str(rng).encode() if rng.random() < 0.5 else rng.randbytes(rng.randint(0, 8))


def _list(item):
    return lambda rng: [item(rng) for _ in range(rng.randint(0, 6))]


def _tuple(item):
    return lambda rng: tuple(item(rng) for _ in range(rng.randint(0, 6)))


def _dict(key):
    return lambda rng: {key(rng): _int(rng) for _ in range(rng.randint(0, 4))}


KINDS = {
    kind.name: kind
    for kind in [
        Kind("bool", bool, (False, True), lambda rng: rng.random() < 0.5),
        Kind("int", int, (0, 1, -1, 2, 10, 255, 1000), _int),
        Kind(
            "float",
            float,
            (0.0, 1.0, -1.0, 0.5, 2.675, 1e-9, 1e9, 9.999, 10**400),
            _float,
        ),
        Kind(
            "str",
            str,
            (
                "",
                " ",
                "a",
                "A",
                "0",
                "ß",
                "a b",
                "a-b",
                "a.b",
                "a/b",
                "\n",
                "*",
                "&",
                "<a>",
                "%20",
                "a=1&b=2",
                "1.0",
                "2024-02-29",
            ),
            _str,
        ),
        Kind("bytes", bytes, (b"", b"\x00", b"a", b"\xff"), _bytes),
        Kind("list[int]", list, ([], [0], [1, 1], [2, 1]), _list(_int), ("int",)),
        Kind("list[float]", list, ([], [0.0], [0.5, 0.5], [0.1, 0.2, 0.3]), _list(_float), ("float",)),
        Kind("list[str]", list, ([], [""], ["a", "a"], ["b", "a"]), _list(_str), ("str",)),
        Kind("dict[str, int]", dict, ({}, {"": 0}, {"a": 1}), _dict(_str), ("str", "int")),
        Kind("dict[int, int]", dict, ({}, {0: 0}, {1: 2}), _dict(_int), ("int", "int")),
        Kind(
            "date",
            date,
            (date(2024, 2, 29), date(2023, 1, 31), date(2023, 12, 31), date(2000, 1, 1)),
            lambda rng: date(1990, 1, 1) + timedelta(days=rng.randint(0, 20_000)),
        ),
        Kind(
            "datetime",
            datetime,
            (datetime(2024, 2, 29), datetime(2023, 12, 31, 23, 59, 59), datetime(2000, 1, 1, 12)),
            lambda rng: datetime(1990, 1, 1) + timedelta(seconds=rng.randint(0, 20_000 * 86_400)),
        ),
        Kind("timedelta", timedelta, (timedelta(0), timedelta(seconds=-1), timedelta(days=1), timedelta(days=365)), _timedelta),
        Kind("Decimal", Decimal, (Decimal(0), Decimal("1.0"), Decimal("2.675"), Decimal(-1)), _decimal),
        Kind("tuple[int, ...]", tuple, ((), (0,), (1, 1), (2, 1)), _tuple(_int), ("int",)),
        Kind("tuple[str, ...]", tuple, ((), ("",), ("a", "a"), ("b", "a")), _tuple(_str), ("str",)),
    ]
}


def _hints(kind: Kind, constants: Iterable, rng: random.Random) -> list:
    """Values of this kind on and around constants from the code under test: `if len(x) > 10` deserves an 11."""
    hints: list = []
    for constant in constants:
        if isinstance(constant, str):
            if kind.type is str:
                hints += [constant, f"a{constant}b"]
            elif kind.type is bytes:
                hints += [constant.encode(errors="replace"), f"a{constant}b".encode(errors="replace")]
            continue
        if kind.type is float:
            hints += [constant * (1 - 1e-4), constant - 1e-7, constant * round(rng.uniform(0, 12), 1)]
        for near in (constant - 1, constant, constant + 1):
            if kind.type is float:
                hints.append(near if abs(near) > 2**53 else float(near))
            elif kind.type is int:
                hints += [int(near)] if abs(near) < 1e18 else []
            elif kind.type in (str, bytes, list, tuple, dict) and isinstance(near, int) and 0 < near <= LONGEST:
                long: Any = kind.type()
                for _ in range(20 * near):  # keep adding random pieces until it is long enough
                    if len(long) >= near:
                        break
                    long = {**long, **kind.make(rng)} if kind.type is dict else long + kind.make(rng)
                hints.append(dict(list(long.items())[:near]) if kind.type is dict else long[:near])
    return hints


def _examples(kind: Kind, examples: Iterable) -> list:
    """The project's own examples of this kind. For a list, what to put in it."""
    wanted = KINDS[kind.items[0]].type if kind.type in (list, tuple) else kind.type
    if wanted is bytes:
        return [value.encode(errors="replace") for value in examples if isinstance(value, str)]
    return [value for value in examples if type(value) is wanted]


def merge(*constants: Iterable) -> tuple:
    """Every constant once, in an order that does not depend on who had it."""
    return tuple(c for _, c in sorted({(type(c).__name__, c) for some in constants for c in some}))


def cases(kinds: Iterable[str], tries: int, seed: int, constants: Iterable = (), examples: Iterable = ()) -> Iterator[tuple]:
    """Yield up to `tries` different argument tuples. Fewer when there are not that many, as with bools.

    Equal arguments within a tuple are common on purpose: ties break laws. `constants` are numbers and
    strings to try values around. `examples` are values to use as they are, half of the time.
    To compare two versions, pass the same ones for both. A kind like `strict=bool` is an
    optional argument.
    """
    shared = _cases(tuple(kinds), tries, seed, tuple(constants), tuple(examples))
    shared[0], ours = itertools.tee(shared[0])
    return ours


@functools.lru_cache(maxsize=256)  # many functions get the same questions, so make each one once
def _cases(*questions) -> list[Iterator[tuple]]:
    return [_make_cases(*questions)]


def _make_cases(kinds: tuple[str, ...], tries: int, seed: int, constants: tuple, examples: tuple) -> Iterator[tuple]:
    rng = random.Random(f"{seed}:{','.join(kinds)}")
    needed = [name for name in kinds if "=" not in name]
    optional = [name.split("=") for name in kinds if "=" in name]
    names = dict.fromkeys(needed + [name for _, name in optional])
    hints = {name: _hints(KINDS[name], constants, rng) for name in names} if constants else {}
    real = {name: _examples(KINDS[name], examples) for name in names} if examples else {}

    def tame(found: dict) -> dict:
        """`ndigits=10**12` would fill the memory, and an optional number is nearly always a size."""
        return {name: [v for v in some if type(v) not in (int, float) or abs(v) <= 1000] for name, some in found.items()}

    def make(name: str, twins: list, hints: dict, real: dict) -> Any:
        kind = KINDS[name]
        if real.get(name) and rng.random() < 0.5:
            some = real[name]
            return kind.type(rng.choices(some, k=rng.randint(1, 4))) if kind.type in (list, tuple) else rng.choice(some)
        roll = rng.random()
        if twins and roll < 0.15:
            return rng.choice(twins)
        if roll < 0.35:
            return rng.choice(kind.nasty)
        if hints.get(name) and roll < 0.55:
            return rng.choice(hints[name])
        return kind.make(rng)

    tame_hints, tame_real = tame(hints), tame(real)

    seen: set[str] = set()
    repeats = 0
    while len(seen) < tries and repeats < 100:
        args: list = []
        for name in needed:
            twins = [arg for arg, kind in zip(args, needed, strict=False) if kind == name]
            value = make(name, twins, hints, real)
            while args and name == "float" and type(value) is int and abs(value) > 10**6:
                value = make(name, [], hints, real)  # a second number is often a size too: nothing can interrupt `2 ** 10**10`
            args.append(value)
        if optional:  # mostly one at a time, to see what it does
            count = 1 if rng.random() < 0.7 else rng.randint(1, len(optional))
            args += [With(option, make(name, [], tame_hints, tame_real)) for option, name in rng.sample(optional, count)]
        text = repr(args)
        if text in seen:
            repeats += 1
            continue
        repeats = 0
        seen.add(text)
        yield tuple(args)


def same(a: Any, b: Any) -> bool:
    """Equality that forgives float rounding and treats NaN as equal to itself. True is not 1."""
    if isinstance(a, bool) != isinstance(b, bool):
        return False
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and float in (type(a), type(b)):
        if abs(a) > 1e300 or abs(b) > 1e300:
            return a == b  # an int may be too big to become a float
        return a != a and b != b or math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12)
    if type(a) is type(b) and isinstance(a, (list, tuple)):
        return len(a) == len(b) and all(map(same, a, b))
    if type(a) is type(b) and isinstance(a, dict):
        return a.keys() == b.keys() and all(same(a[key], b[key]) for key in a)
    return bool(a == b)


def simpler(value: Any) -> Iterator[Any]:
    """Yield values a person would find easier to read than `value`, simplest first."""
    if isinstance(value, With):
        yield from (With(value.name, candidate) for candidate in simpler(value.value))
    elif isinstance(value, bool):
        if value:
            yield False
    elif isinstance(value, (int, float)):
        if isinstance(value, int) and abs(value) > 10**15:  # round, or as it is: nobody can read the halves in between
            digits = len(str(abs(value)))
            smaller = (10 ** (digits // 2), 10 ** (digits - 2), 10 ** (digits - 1))
        else:
            smaller = (int(value / 2), int(value), value - 1 if value > 0 else value + 1)
        for candidate in (0, 1, 2, abs(value), *smaller):
            candidate = type(value)(candidate)
            if (abs(candidate), candidate < 0) < (abs(value), value < 0):
                yield candidate
    elif type(value) is date:
        for candidate in (date(2000, 1, 1), date(2023, value.month, min(value.day, 28)), date(2023, 1, value.day)):
            if abs(candidate - date(2023, 1, 1)) < abs(value - date(2023, 1, 1)):
                yield candidate
    elif isinstance(value, dict):
        for key in value:
            yield {k: v for k, v in value.items() if k != key}
        for key, item in value.items():
            for candidate in simpler(item):
                yield {**value, key: candidate}
    elif isinstance(value, tuple):
        yield from map(tuple, simpler(list(value)))
    elif isinstance(value, str) and value in WORDS:
        return  # a word is easier to read than what is left of it
    elif isinstance(value, (str, bytes, list)):
        for size in (len(value), len(value) // 2, 1):
            if size:
                for start in range(0, len(value), size):
                    yield value[:start] + value[start + size :]
        for kind in KINDS.values():  # one odd character often says more than several plain ones
            if kind.type is type(value) and not kind.items:
                yield from (nasty for nasty in kind.nasty if len(nasty) < len(value))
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

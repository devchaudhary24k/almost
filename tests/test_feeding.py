import bisect
import functools
import math
import posixpath
import random
import types
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import NewType, Optional

import pytest

from almost_laws import guard
from almost_laws.feeding import audition, constants, options, public
from almost_laws.values import KINDS, cases

Name = NewType("Name", str)


@pytest.fixture(autouse=True, scope="module")
def alarms():
    guard.install()


def feed(function):
    return audition(function, lambda: None)


def alike(function):
    return [s for s in feed(function)[0] if len(set(s)) == 1]


def offered(module):
    return [name for name, _ in public(module)]


def test_sees_builtins_and_cached_functions():
    assert "floor" in offered(math)
    assert "insort" in offered(bisect)
    assert {"normpath", "commonprefix"} <= set(offered(posixpath))
    module = types.ModuleType("remembers")
    exec("import functools\nfrom os.path import join\n@functools.lru_cache\ndef twice(x: int): return 2 * x\n", vars(module))
    assert offered(module) == ["twice"]


def test_reads_hints():
    def one(x: Optional[Iterable[str]]): return list(x)  # fmt: skip # noqa: UP045

    def two(x: Sequence[float] | bytes): return len(x)  # fmt: skip

    def three(x: Name): return x.upper()  # fmt: skip

    def four(x: "Mapping[int, int]"): return len(x)  # fmt: skip # noqa: F821

    assert feed(one)[0] == [("list[str]",)]
    assert sorted(feed(two)[0]) == [("bytes",), ("list[float]",)]
    assert feed(three)[0] == [("str",)]
    assert feed(four)[0] == [("dict[int, int]",)]


def test_unhinted_functions_get_varied_kinds():
    assert {("int",), ("str",), ("list[int]",), ("dict[str, int]",)} <= set(alike(lambda x: str(x)))
    assert {("int", "int"), ("str", "str")} <= set(alike(lambda a, b: (a, b)))


def test_accepts_mixed_arguments():
    def cut(text: str, size: int): return text[:size]  # fmt: skip

    assert feed(cut) == ([("str", "int")], None)


def test_accepts_a_function_that_only_modifies_its_argument():
    def sort(items: list[int]): items.sort()  # fmt: skip

    assert feed(sort) == ([("list[int]",)], None)


def _path(x: Path): return x  # fmt: skip


def _unknown(x: "OnlyForTypeCheckers"): return x  # fmt: skip # noqa: F821


def _four(a: int, b: int, c: int, d: int): return a  # fmt: skip


def _keyword(x: str, *, sep): return x  # fmt: skip


def _picky(x: str): raise ValueError  # fmt: skip


def _constant(x: str): return 7  # fmt: skip


def _random(x: int): return random.random()  # fmt: skip


def _generator(x: int): yield x  # fmt: skip


@pytest.mark.parametrize(
    "function, reason",
    [
        (_path, "x wants pathlib.Path"),
        (_unknown, "x wants OnlyForTypeCheckers"),
        (_four, "needs 4 arguments"),
        (_keyword, "needs the keyword argument sep"),
        (_picky, "rejects nearly everything"),
        (_constant, "gives the same answer to everything"),
        (_random, "cannot be compared"),
        (_generator, "cannot be compared"),
        (functools.lru_cache(_four), "needs 4 arguments"),
    ],
)
def test_says_why_a_function_is_not_judged(function, reason):
    signatures, why = feed(function)
    assert signatures == []
    assert reason in why


def test_reads_constants_from_code():
    def rule(x):
        """Not a constant worth trying."""
        return len(x) > 10 or x in ("yes", b"no") or [y for y in x if y == 2.5]

    assert {10, "yes", "no", 2.5} <= set(constants(rule))
    assert rule.__doc__ not in constants(rule)
    assert constants(math.floor) == ()


def test_every_container_says_what_is_inside():
    assert all(bool(kind.items) == (kind.type in (list, dict, tuple)) for kind in KINDS.values())


HINTS = """
from __future__ import annotations
TYPE_CHECKING = False
if TYPE_CHECKING:
    import datetime as dt
    from typing import TypeAlias
    from nowhere import Table
    Number: TypeAlias = "float | Table"

def alias(x: Number): return x
def partly(x: Table | dt.timedelta): return x
def nested(x: tuple[int, ...]): return x
def not_ours(x: Table): return x
"""


def test_understands_names_that_exist_only_for_type_checkers(tmp_path, monkeypatch):
    (tmp_path / "hinting.py").write_text(HINTS)
    monkeypatch.syspath_prepend(tmp_path)
    import hinting

    assert feed(hinting.alias)[0] == [("float",)]
    assert feed(hinting.partly)[0] == [("timedelta",)]
    assert feed(hinting.nested)[0] == [("tuple[int, ...]",)]
    assert feed(hinting.not_ours) == ([], "x wants Table")


def test_optional_arguments_get_a_round_of_their_own():
    def cut(text: str, size=3, *, strip: bool = False, key=None): return text[:size].strip(" " * strip)  # fmt: skip

    assert feed(cut)[0] == [("str",)]
    assert options(cut, ("str",), lambda: None) == ["size=int", "strip=bool"]


def test_three_arguments_and_none():
    def between(low: int, x: int, high: int): return low <= x <= high  # fmt: skip

    def greeting(loud=False): return "HI" if loud else "hi"  # fmt: skip

    assert feed(between)[0] == [("int", "int", "int")]
    assert feed(greeting)[0] == [()]
    assert options(greeting, (), lambda: None) == ["loud=bool"]


LIMITS = [1, 777, b"raw"]


def _private(x):
    return x > 4321


def test_constants_include_tables_and_private_helpers():
    def rule(x):
        return x in LIMITS or _private(x) or x == 12

    assert {12, 777, 4321, "raw"} <= set(constants(rule))


def test_only_the_first_number_is_huge():
    first, second = zip(*cases(("float", "float"), 1000, 0), strict=True)
    assert max(abs(x) for x in first if type(x) is int) > 10**20
    assert max(abs(x) for x in second if type(x) is int) <= 10**6

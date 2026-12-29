import bisect
import functools
import math
import posixpath
import random
import types
from collections.abc import Iterable, Sequence
from decimal import Decimal
from typing import NewType, Optional

import pytest

from almost_laws import guard
from almost_laws.feeding import audition, constants, public
from almost_laws.values import KINDS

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


def _decimal(x: Decimal): return x  # fmt: skip


def _unknown(x: "OnlyForTypeCheckers"): return x  # fmt: skip # noqa: F821


def _three(a: int, b: int, c: int): return a  # fmt: skip


def _keyword(x: str, *, sep): return x  # fmt: skip


def _picky(x: str): raise ValueError  # fmt: skip


def _constant(x: str): return 7  # fmt: skip


def _random(x: int): return random.random()  # fmt: skip


def _generator(x: int): yield x  # fmt: skip


@pytest.mark.parametrize(
    "function, reason",
    [
        (_decimal, "x wants decimal.Decimal"),
        (_unknown, "x wants OnlyForTypeCheckers"),
        (_three, "needs 3 arguments"),
        (_keyword, "needs the keyword argument sep"),
        (_picky, "rejects nearly everything"),
        (_constant, "gives the same answer to everything"),
        (_random, "cannot be compared"),
        (_generator, "cannot be compared"),
        (functools.lru_cache(_three), "needs 3 arguments"),
        (lambda *xs: xs, "has no required arguments"),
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
    assert all(bool(kind.items) == (kind.type in (list, dict)) for kind in KINDS.values())

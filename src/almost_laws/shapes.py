"""The shapes a law can take.

A shape's `check` answers one question about one input: True (the law held),
False (it broke), or None (this input could not have told us anything). `None`
matters: `f(f(x)) == f(x)` is no evidence when `f(x)` is already `x`.
"""

from collections.abc import Callable
from dataclasses import dataclass

from almost_laws.guard import call
from almost_laws.values import same


@dataclass(frozen=True)
class Shape:
    name: str
    statement: str  # `f` and `g` are replaced by real names
    check: Callable[..., bool | None]
    takes: int = 1  # how many inputs `check` wants
    arity: int = 1  # how many arguments `f` takes
    kinds: tuple[str, ...] | None = None  # None: any kind
    pair: bool = False  # relates two functions


CRASHES = (ArithmeticError, AssertionError, AttributeError, LookupError, NameError, RecursionError)


def _never_crashes(f, x):
    try:
        call(f, x)
    except CRASHES:
        return False
    except Exception:
        return None  # a ValueError or TypeError is the function politely declining
    return True


def _idempotent(f, x):
    once = call(f, x)
    return None if same(once, x) else same(call(f, once), once)


def _involution(f, x):
    once = call(f, x)
    return None if same(once, x) else same(call(f, once), x)


def _order_blind(f, x):
    return None if x == x[::-1] else same(call(f, x), call(f, x[::-1]))


def _case_blind(f, x):
    return None if x.upper() == x.lower() else same(call(f, x.upper()), call(f, x.lower()))


def _space_blind(f, x):
    return same(call(f, f" {x} "), call(f, x))


def _keeps_length(f, x):
    result = call(f, x)
    return None if type(result) is not type(x) or same(result, x) else len(result) == len(x)


def _monotone(f, a, b):
    if a == b:
        return None
    low, high = call(f, min(a, b)), call(f, max(a, b))
    return None if same(low, high) else bool(low < high)


def _leaves_input_alone(f, x):
    def before_and_after(value):
        f(value)
        return value

    return same(call(before_and_after, x), x)


def _commutative(f, a, b):
    return None if same(a, b) else same(call(f, a, b), call(f, b, a))


def _associative(f, a, b, c):
    return same(call(f, call(f, a, b), c), call(f, a, call(f, b, c)))


def _self_merge(f, a):
    return same(call(f, a, a), a)


def _round_trip(f, g, x):
    there = call(f, x)
    if same(there, x):
        return None
    try:
        return same(call(g, there), x)
    except Exception:
        return False  # f was happy with x, so g choking on the result is a failure to come back


SEQUENCES = ("list[int]", "list[str]")
MUTABLE = (*SEQUENCES, "dict[str, int]")

SHAPES = [
    Shape("never crashes", "f(x) never crashes", _never_crashes),
    Shape("idempotent", "f(f(x)) == f(x)", _idempotent),
    Shape("involution", "f(f(x)) == x", _involution),
    Shape("order-blind", "f(x) == f(reversed x)", _order_blind, kinds=SEQUENCES),
    Shape("case-blind", "f(x.upper()) == f(x.lower())", _case_blind, kinds=("str",)),
    Shape("space-blind", "f(' ' + x + ' ') == f(x)", _space_blind, kinds=("str",)),
    Shape("keeps length", "len(f(x)) == len(x)", _keeps_length, kinds=("str", "bytes", *MUTABLE)),
    Shape("monotone", "a < b means f(a) <= f(b)", _monotone, takes=2, kinds=("int", "float", "date")),
    Shape("leaves input alone", "f(x) does not modify x", _leaves_input_alone, kinds=MUTABLE),
    Shape("commutative", "f(a, b) == f(b, a)", _commutative, takes=2, arity=2),
    Shape("associative", "f(f(a, b), c) == f(a, f(b, c))", _associative, takes=3, arity=2),
    Shape("self-merge", "f(a, a) == a", _self_merge, arity=2),
    Shape("round trip", "g(f(x)) == x", _round_trip, pair=True),
]

"""The shapes a law can take.

A shape's `check` answers one question about one input: True (the law held),
False (it broke), or None (this input could not have told us anything). `None`
matters: `f(f(x)) == f(x)` is no evidence when `f(x)` is already `x`, and two
empty answers agreeing says little about why they are empty.

A function may refuse an input by raising. If it refuses the original, that is `None`:
the check lets the exception out. If it took the original and refuses the transformed
one, the law broke, unless the law never promised that input was acceptable.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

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
    mixed: bool = False  # `f` may take two different kinds, and `check` wants exactly those

    def inputs(self, signature: tuple[str, ...]) -> tuple[str, ...] | None:
        """The kinds `check` wants for a function with this signature, or None if the shape does not apply."""
        if len(signature) != self.arity or "=" in signature[0] or (self.kinds and signature[0] not in self.kinds):
            return None
        if self.mixed:
            return signature
        return signature[:1] * self.takes if len(set(signature)) == 1 else None


CRASHES = (ArithmeticError, AssertionError, AttributeError, LookupError, NameError, RecursionError)
REFUSED = object()


def _agree(a, b):
    """Are two answers the same? Two empty ones are no evidence: most inputs may lead there."""
    empty = not a and type(a) not in (int, float)  # zero is a real answer
    return None if empty and same(a, b) else same(a, b)


def _odd_case(x):
    """Does `x` hold a letter like `ß` or `İ`, which changing case and back turns into something else?"""
    up, low = x.upper(), x.lower()
    return up.lower() != low or low.upper() != up or not len(x) == len(up) == len(low)


def _never_crashes(f, x):
    try:
        call(f, x)
    except CRASHES:
        return False
    except Exception:
        return None  # a ValueError or TypeError is the function politely declining
    return True


def _attempt(f, *args):
    """Call with a transformed input. A refusal becomes an answer, equal to no other."""
    try:
        return call(f, *args)
    except Exception:
        return REFUSED


def _again(f, once, x):
    """Feed an answer back in. Nobody promised that would work if it is a different type from the input."""
    twice = _attempt(f, once)
    if twice is REFUSED and type(once) is not type(x):
        raise TypeError("not something this function takes")
    return twice


def _either_way(f, one, other):
    """Two inputs that should get the same answer. Refusing both is no evidence, refusing one is a failure."""
    a, b = _attempt(f, *one), _attempt(f, *other)
    return None if a is REFUSED and b is REFUSED else _agree(a, b)


def _idempotent(f, x):
    once = call(f, x)
    return None if same(once, x) else same(_again(f, once, x), once)


def _involution(f, x):
    once = call(f, x)
    return None if same(once, x) else same(_again(f, once, x), x)


def _order_blind(f, x):
    return None if x == x[::-1] else _either_way(f, [x], [x[::-1]])


def _case_blind(f, x):
    return None if x.upper() == x.lower() or _odd_case(x) else _either_way(f, [x.upper()], [x.lower()])


def _space_blind(f, x):
    here = call(f, x)
    return _agree(_attempt(f, f" {x} "), here)


def _keeps_length(f, x):
    if isinstance(x, str) and _odd_case(x):
        return None
    result = call(f, x)
    return None if type(result) is not type(x) or same(result, x) else len(result) == len(x)


def _monotone(f, a, b):
    if a == b:
        return None
    low, high = call(f, min(a, b)), call(f, max(a, b))
    if isinstance(low, (str, bytes)) and not isinstance(a, date):
        return None  # "10" < "2" surprises nobody
    return None if same(low, high) else bool(low < high)


def _leaves_input_alone(f, x):
    def before_and_after(value):
        f(value)
        return value

    return same(call(before_and_after, x), x)


def _commutative(f, a, b):
    return None if same(a, b) else _either_way(f, [a, b], [b, a])


def _associative(f, a, b, c):
    ab, bc = call(f, a, b), call(f, b, c)
    if type(ab) is not type(a) or type(bc) is not type(a):
        return None
    return _either_way(f, [ab, c], [a, bc])


def _self_merge(f, a):
    return same(call(f, a, a), a)


def _settles(f, a, b):
    once = call(f, a, b)
    return None if type(once) is not type(a) or same(once, a) else same(_attempt(f, once, b), once)


def _piecewise(f, a, b):
    if not a or not b:
        return None
    first, second = call(f, a), call(f, b)
    if not isinstance(first, (str, bytes, list)):
        return None  # about output that can be made in chunks, not about sums
    pieces = first + second
    return None if same(pieces, a + b) else _agree(_attempt(f, a + b), pieces)


def _round_trip(f, g, x):
    there = call(f, x)
    if same(there, x):
        return None
    return same(_attempt(g, there), x)


def _lossy_round_trip(f, g, x):
    there = call(f, x)
    if type(there) is type(x):
        return None  # two clean-ups of the same text nearly always obey this
    back = _attempt(g, there)
    if back is REFUSED:
        return False
    if type(back) is not type(x) or same(back, x):
        return None  # g does not lead back to where f starts, or this is an ordinary round trip
    return same(_attempt(f, back), there)


def _idle(answer, x):
    """Did the function hand its input back, perhaps beside a blank, like `("abc", None)`?"""
    return same(answer, x) or (isinstance(answer, tuple) and any(same(part, x) for part in answer))


def _same_answer(f, g, x):
    if (f.__module__, f.__qualname__) > (g.__module__, g.__qualname__):
        return None  # judged the other way around
    here, there = call(f, x), _attempt(g, x)
    return None if _idle(here, x) and _idle(there, x) else _agree(here, there)


SEQUENCES = ("list[int]", "list[float]", "list[str]")
ORDERED = ("int", "float", "date", "datetime", "timedelta", "Decimal")
MUTABLE = (*SEQUENCES, "dict[str, int]", "dict[int, int]")

SHAPES = [
    Shape("never crashes", "f(x) never crashes", _never_crashes),
    Shape("idempotent", "f(f(x)) == f(x)", _idempotent),
    Shape("involution", "f(f(x)) == x", _involution),
    Shape("order-blind", "f(x) == f(reversed x)", _order_blind, kinds=(*SEQUENCES, "tuple[int, ...]", "tuple[str, ...]")),
    Shape("case-blind", "f(x.upper()) == f(x.lower())", _case_blind, kinds=("str",)),
    Shape("space-blind", "f(' ' + x + ' ') == f(x)", _space_blind, kinds=("str",)),
    Shape("keeps length", "len(f(x)) == len(x)", _keeps_length, kinds=("str", "bytes", *MUTABLE)),
    Shape(
        "monotone",
        "a < b means f(a) <= f(b)",
        _monotone,
        takes=2,
        kinds=ORDERED,
    ),
    Shape("leaves input alone", "f(x) does not modify x", _leaves_input_alone, kinds=MUTABLE),
    Shape("commutative", "f(a, b) == f(b, a)", _commutative, takes=2, arity=2),
    Shape("associative", "f(f(a, b), c) == f(a, f(b, c))", _associative, takes=3, arity=2),
    Shape("self-merge", "f(a, a) == a", _self_merge, arity=2),
    Shape("settles", "f(f(a, b), b) == f(a, b)", _settles, takes=2, arity=2, mixed=True),
    Shape("piecewise", "f(a + b) == f(a) + f(b)", _piecewise, takes=2, kinds=("str", "bytes", *SEQUENCES)),
    Shape("round trip", "g(f(x)) == x", _round_trip, pair=True),
    Shape("lossy round trip", "f(g(f(x))) == f(x)", _lossy_round_trip, pair=True),
    Shape("same answer", "f(x) == g(x)", _same_answer, pair=True),
]

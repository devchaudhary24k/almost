import pytest

from almost_laws import guard
from almost_laws.shapes import SHAPES
from almost_laws.values import cases, same

CHECK = {shape.name: shape.check for shape in SHAPES}
SHAPE = {shape.name: shape for shape in SHAPES}


@pytest.fixture(autouse=True, scope="module")
def alarms():
    guard.install()


def picky(x):
    if x[:1] == [2]:
        raise ValueError
    return sum(x)


def test_refusing_only_the_transformed_input_is_a_failure():
    assert CHECK["order-blind"](picky, [1, 2]) is False
    assert CHECK["order-blind"](picky, [1, 3]) is True
    assert CHECK["order-blind"](picky, [2, 1, 2]) is None

    def short(x):
        if len(x) > 3:
            raise ValueError
        return x.upper()

    assert CHECK["space-blind"](short, "ab") is False
    assert CHECK["piecewise"](short, "ab", "cd") is False


def test_feeding_back_another_type_was_never_promised():
    with pytest.raises(TypeError):
        CHECK["idempotent"](lambda x: ord(x), "a")


def test_odd_letters_are_not_evidence_about_case():
    for text in ("ß", "aİ"):
        assert CHECK["case-blind"](str.lower, text) is None
        assert CHECK["keeps length"](str.lower, text) is None
    assert CHECK["case-blind"](str.lower, "aB") is True


def test_empty_answers_agreeing_is_not_evidence():
    assert CHECK["order-blind"](lambda x: False, [1, 2]) is None
    assert CHECK["order-blind"](sum, [0, 1, -1]) is True


def test_lossy_round_trip():
    def parse(text): return tuple(text.split())  # fmt: skip

    def show(words): return " ".join(words)  # fmt: skip

    assert CHECK["lossy round trip"](parse, show, " a  b") is True
    assert CHECK["lossy round trip"](parse, show, "a b") is None  # an ordinary round trip
    assert CHECK["lossy round trip"](parse, len, "a b") is None  # does not lead back to a string


def test_a_mixed_shape_takes_both_kinds():
    assert SHAPE["settles"].inputs(("str", "int")) == ("str", "int")
    assert SHAPE["commutative"].inputs(("str", "int")) is None
    assert SHAPE["associative"].inputs(("int", "int")) == ("int", "int", "int")
    assert SHAPE["order-blind"].inputs(("str",)) is None
    assert CHECK["settles"](lambda text, size: text[:size], "abc", 2) is True


def test_cases_are_different_and_may_run_out():
    assert len({repr(c) for c in cases(("str",), 1000, 0)}) == 1000
    assert sorted(cases(("bool",), 1000, 0)) == [(False,), (True,)]


def test_cases_try_values_around_constants():
    plain = [len(x) for (x,) in cases(("list[int]",), 300, 0)]
    steered = [len(x) for (x,) in cases(("list[int]",), 300, 0, constants=[10])]
    assert max(plain) < 9
    assert {9, 10, 11} <= set(steered)
    assert ("yes",) in list(cases(("str",), 300, 0, constants=["yes"]))


def test_same_is_strict_where_it_matters():
    assert same(0.1 + 0.2, 0.3) and same(9, 9.000000000000002) and same(float("nan"), float("nan"))
    assert not same(1e-9, 0.0)
    assert not same(True, 1)
    assert not same(10**400, 1.0)

import inspect

import pytest

from almost_laws.diff import Side, compare
from almost_laws.examples import gather
from almost_laws.methods import methods
from almost_laws.screen import render
from almost_laws.values import cases
from almost_laws.worker import ENOUGH_TIME, Worker

MONEY = '''
class Money:
    """
    >>> Money("EUR 5").amount
    5
    """

    kinds = "EUR", "USD"

    def __init__(self, text: str):
        self.kind, amount = text.split()
        if self.kind not in self.kinds:
            raise ValueError(text)
        self.amount = int(amount)

    def times(self, by: int) -> int:
        return {times}

    @property
    def doubled(self) -> int:
        return self.amount * 2

    @classmethod
    def parse(cls, text: str) -> str:
        return cls(text).kind

    def __str__(self) -> str:
        return f"{{self.kind}} {{self.amount}}"

    def __eq__(self, other) -> bool:
        return self.amount == other.amount

    def plus(self, other: "Money") -> int:
        return self.amount + other.amount

    def _secret(self) -> int:
        return 1
'''
TESTS = """
CASES = ["USD 12", "EUR -3"]


def test_money():
    for text in CASES:
        assert Money(text).amount


def test_other():
    assert unrelated("not money")
"""


def project(directory, times="self.amount * by", tests=TESTS):
    (directory / "tests").mkdir(parents=True)
    (directory / "money.py").write_text(MONEY.format(times=times))
    (directory / "tests" / "test_money.py").write_text(tests)
    return directory


def test_a_method_becomes_a_function():
    space = {"__name__": "money"}
    exec(MONEY.format(times="self.amount * by"), space)
    found = {name: (function, shown) for name, function, shown in methods(space["Money"], lambda f: True)}
    assert set(found) == {f"Money.{n}" for n in ("__init__", "times", "doubled", "plus", "parse", "__str__", "__eq__")}
    times, shown = found["Money.times"]
    assert times("EUR 5", 3) == 15
    assert shown.format("'EUR 5'", 3) == "Money('EUR 5').times(3)"
    assert len(inspect.signature(times).parameters) == 2
    plus, shown = found["Money.plus"]
    assert plus("EUR 5", "USD 6") == 11
    assert shown.format(1, 2) == "Money(1).plus(Money(2))"
    assert found["Money.doubled"][0]("EUR 5") == 10
    assert found["Money.__eq__"][0]("EUR 5", "USD 5") is True
    assert found["Money.__eq__"][1].format(1, 2) == "Money(1) == Money(2)"


def test_an_object_that_can_be_empty_is_not_only_tested_empty():
    class Bag:
        def __init__(self, items: str = ""):
            self.items = items

        def add(self, item: str):
            self.items += item

    _, (_, add, shown) = methods(Bag, lambda f: True)
    assert add("a", "b").items == "ab"  # it returns nothing, so we get the changed object
    assert shown.format("'a'", "'b'") == "Bag('a').add('b')"


def test_examples_come_from_tests_that_use_the_name(tmp_path):
    found = gather([project(tmp_path)])
    assert {"USD 12", "EUR -3", "EUR 5"} <= set(found["Money"])
    assert "not money" not in found["Money"]


@pytest.mark.parametrize("times, verdict", [("by * self.amount", "same"), ("self.amount * abs(by)", "changed")])
def test_compares_inside_classes(tmp_path, times, verdict):
    old, new = project(tmp_path / "old"), project(tmp_path / "new", times)
    result = compare("money", Side([old]), Side([new]), tries=300, examples=[old])
    assert result["verdict"] == verdict
    assert result["functions"]["money.Money.times"]["outcome"] == verdict
    if verdict == "changed":
        assert ".times(-1)" in render(result)


def test_a_class_that_is_gone_is_one_loss(tmp_path):
    old, new = project(tmp_path / "old"), tmp_path / "new"
    new.mkdir()
    (new / "money.py").write_text("")
    result = compare("money", Side([old]), Side([new]), examples=[old])
    assert {name: about["outcome"] for name, about in result["functions"].items()} == {"money.Money": "gone"}


def test_a_slow_function_does_not_hold_up_the_rest(monkeypatch):
    clock = iter(range(1000))
    monkeypatch.setattr("almost_laws.worker.time.monotonic", lambda: next(clock))
    worker = Worker(None)
    worker.beat = lambda: None
    worker.functions["m.f"] = lambda x: x + 1
    answers = worker.answers(["m.f"], ["int"], tries=20, seed=0, constants=[], examples=[])["answers"]
    assert None not in answers[:ENOUGH_TIME]
    assert set(answers[ENOUGH_TIME:]) == {None}  # unclear, and there is still one for every input
    assert len(answers) == 20


def test_half_of_the_inputs_are_examples():
    drawn = [x for (x,) in cases(["str"], 200, 0, examples=[f"EUR {i}" for i in range(500)] + [7])]
    assert 70 < sum(x.startswith("EUR ") for x in drawn) < 130
    assert any("EUR 1" in x for (x,) in cases(["list[str]"], 50, 0, examples=["EUR 1"]))


def test_real_arguments_come_before_other_values_nearby(tmp_path):
    (tmp_path / "test_money.py").write_text("""
TABLE = ["EUR 1", "EUR 2"]

@pytest.mark.parametrize(("text", "answer"), [("EUR 3", "three"), pytest.param("EUR 4", "four")])
def test_rows(text, answer):
    assert Money(text).word == answer, "message"

@pytest.mark.parametrize("text", TABLE)
def test_table(text):
    Money(text)

def test_loop():
    again = "EUR 7"
    for text, _ in [("EUR 5", "five"), ("EUR 6", "six")]:
        Money(text), Money(text=again), few("a") == "b"
    [Money(f"EUR {i}") for i in (8, 9)], Money("EUR 10"), Money("EUR 11")
""")
    found = gather([tmp_path])
    assert {f"EUR {i}" for i in (1, 2, 3, 4, 5, 6, 7, 10, 11)} <= set(found["Money"])
    nearby = {"three", "four", "five", "six", "message"} & set(found["Money"])
    assert nearby and len(nearby) <= len(found["Money"]) / 2
    assert {"a", "b"} <= set(found["few"])  # too few real ones, so everything nearby may help

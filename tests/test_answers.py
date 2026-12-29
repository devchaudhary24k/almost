"""What counts as an answer, and what counts as having looked."""

import time

import pytest
from test_diff import TOTAL, changed, total, write  # noqa: F401  (`changed` is a fixture)

from almost_laws import guard
from almost_laws.diff import compare
from almost_laws.feeding import audition
from almost_laws.screen import render

CHECK = "def check(s: str) -> None:\n    if {}:\n        raise ValueError(s)\n"
LAZY = "def pairs(items: list[int]):\n    {}\n"
BOX = """
class _Box:
    def __init__(self, items):
        self._hidden = object()
        self.size = {}
        self.first = items[0] if items else None
def box(items: list[int]):
    return _Box(items)
"""


def only(result):
    [about] = result["functions"].values()
    return about


@pytest.mark.parametrize(
    ("before", "after", "example"),
    [
        (CHECK.format("'-' in s"), CHECK.format("s[:1] == '-'"), ("raises ValueError", "None")),
        (LAZY.format("yield from items"), LAZY.format("yield from items[:2]"), ("iter([0, 0, 0])", "iter([0, 0])")),
        (LAZY.format("return iter(items)"), LAZY.format("return iter(sorted(items))"), ("iter([1, 0])", "iter([0, 1])")),
        (
            LAZY.format("for i in items: yield 1 // i if i != 1 else 1"),
            LAZY.format("for i in items: yield 1 // i if i else 0"),
            ("raises ZeroDivisionError", "iter([0])"),
        ),
        (
            LAZY.format("for i in items: yield 6 // (i - 1)"),
            LAZY.format("for i in items: yield 6 // (i - 1) if i - 1 else 0"),
            ("raises ZeroDivisionError", "iter([0])"),
        ),
        (BOX.format("len(items)"), BOX.format("len(items) + 1"), ("_Box(size=0)", "_Box(size=1)")),
    ],
)
def test_a_changed_answer_of_any_kind_is_seen(changed, before, after, example):  # noqa: F811
    assert changed(before, before)["verdict"] == "same"
    about = only(changed(before, after))
    assert about["outcome"] == "changed"
    assert (about["example"]["before"], about["example"]["after"]) == example


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (LAZY.format("return iter(items)"), LAZY.format("yield from items")),
        (LAZY.format("return iter([i for i in items if i > 0])"), LAZY.format("return filter(lambda i: i > 0, items)")),
        ("import itertools\n" + LAZY.format("return itertools.count(len(items))"),)
        + (LAZY.format("n = len(items)\n    while True:\n        yield n\n        n += 1"),),
        (BOX.format("len(items)"), BOX.format("len(items)\n        self.added = 1")),
        (BOX.format("len(items)"), BOX.format("len(items)").replace("_hidden", "_other")),
    ],
)
def test_a_harmless_rewrite_is_quiet(changed, before, after):  # noqa: F811
    assert changed(before, after)["verdict"] == "same"


def test_an_iterator_that_reaches_outside_is_caught(changed):  # noqa: F811
    after = LAZY.format("yield from items\n    open('x', 'w')")
    assert only(changed(LAZY.format("yield from items"), after))["reason"] == "touches the outside world (open)"


HELPER = "def _rate(x):\n    return {}\ndef unused(a, b, c, d):\n    return {}\n" + total("return _rate(sum(prices))")


def test_a_private_function_is_checked_when_a_public_one_runs_it(changed):  # noqa: F811
    result = changed(HELPER.format("x * 2", 1), HELPER.format("x + x", 1))
    assert result["verdict"] == "same"
    assert result["edited"] == {"cart._rate": True}


def test_says_first_that_it_did_not_look(changed):  # noqa: F811
    result = changed(HELPER.format("x", 1), HELPER.format("x", 2))
    assert result["verdict"] == "unchecked"
    text = render(result)
    assert text.startswith("This change edited code, but none of it could be checked.")
    assert "No differences" not in text
    assert "cart.unused  needs 4 arguments" in text


@pytest.mark.parametrize("change", ["class _Cart:\n    def add(self, x):\n        return x\n", "RATES = {1: 2}\n"])
def test_an_edited_class_or_table_that_we_did_not_run_is_listed(changed, change):  # noqa: F811
    result = changed(TOTAL + change, TOTAL + change.replace("2", "3").replace("return x", "return 1"))
    assert result["verdict"] == "unchecked"
    assert "cart._Cart.add  edited" in render(result) or "cart.RATES  edited" in render(result)


def test_documentation_is_not_an_edit(changed):  # noqa: F811
    after = "import os\n# why\n" + total('"""Add up."""\n    return sum(prices)').replace("list[int]", "'list[int]'")
    result = changed(TOTAL, after)
    assert (result["verdict"], result["edited"]) == ("same", {})


def test_a_name_that_became_something_else_is_not_gone(changed):  # noqa: F811
    result = changed(TOTAL + "def rates():\n    return {}\n", TOTAL + "rates = {}\n")
    assert result["functions"]["cart.rates"]["outcome"] == "unchecked"


def test_a_dropped_reexport_is_gone_only_from_where_it_was_offered(changed):  # noqa: F811
    files = {"cart/__init__.py": "", "cart/_core.py": TOTAL, "cart/money.py": TOTAL, "cart/shop.py": ""}
    before = files | {"cart/shop.py": "from cart.money import *\n"}
    assert changed(before, files, module="cart.shop")["functions"] == {}
    before = files | {"cart/__init__.py": "from cart._core import total\n"}
    assert changed(before, files)["functions"]["cart.total"]["outcome"] == "gone"


@pytest.mark.parametrize(
    "text",
    [
        "import os\ndef who(x: int) -> int:\n    return os.getpid() + x\n",
        "import time\ndef when(x: int) -> int:\n    return int(time.time()) + x\n",
        "class Thing: pass\nthing = Thing()\ndef where(x: int) -> int:\n    return id(thing) + x\n",
        "class Thing: pass\nthing = Thing()\ndef where(x: int) -> str:\n    return f'{thing} {x}'\n",
        # What it answers depends on what it was asked, and only one side was asked about 77.
        "seen = set()\nclass Shop:\n    def __init__(self, x: int):\n        self.x = x\n"
        "    def visit(self) -> int:\n        seen.add(self.x)\n        return 77 in seen and self.x > 0\n",
    ],
)
def test_an_answer_that_would_not_repeat_is_no_alarm(changed, text):  # noqa: F811
    after = text.replace(
        "return ",
        "y = 77 if False else 0\n        return " if "class Shop" in text else "return 0 + " if "int:" in text else "return ",
    )
    result = changed(text, after)
    assert result["verdict"] in ("same", "unchecked"), result["functions"]


CART = """
class Cart:
    def __init__(self, items: list[int]):
        self.items = items
    def add(self, x: int):
        self.items.append(x)
    def total(self) -> int:
        return sum(self.items)
"""


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("items: list[int])", "items: list[int], rate: int = 1)"),
        ("def add(self, x: int):", "def add(self, x: int = 1):"),
        ("def add(self, x: int):", "def add(self, x: int, y, z):"),
        ("def total(self) -> int:", "@property\n    def total(self) -> int:"),
        ("self.items = items", "self.items = items\n        self.count = 0"),
    ],
)
def test_a_method_that_is_called_differently_is_not_gone_or_wrong(changed, old, new):  # noqa: F811
    result = changed(CART, CART.replace(old, new))
    assert result["verdict"] in ("same", "unchecked"), result["functions"]


def test_a_method_that_changes_its_object_differently_is_seen(changed):  # noqa: F811
    result = changed(CART, CART.replace("append(x)", "insert(0, x)"))
    assert result["functions"]["cart.Cart.add"]["outcome"] == "changed"


def test_a_function_that_always_says_yes_is_compared_but_not_called_checked(changed):  # noqa: F811
    text = "def fits(s: str) -> bool:\n    return {}\n"
    same = changed(text.format("len(s) < 9999"), text.format("len(s) <= 9998"))
    assert (same["verdict"], only(same)["reason"]) == ("unchecked", "gives the same answer to everything")
    assert changed(text.format("len(s) < 9999"), text.format("len(s) > 9999"))["verdict"] == "changed"


def test_an_input_of_the_wrong_type_is_no_alarm(changed):  # noqa: F811
    before = "def is_id(s):\n    return isinstance(s, str) and s[:1].isalpha()\n"
    after = "def is_id(s: str):\n    return s[:1].isalpha()\n"
    assert changed(before.replace("(s)", "(s: str)", 1), after)["verdict"] == "same"


def test_a_slow_function_of_two_arguments_does_not_hold_up_everyone():
    function = lambda a, b: time.sleep(0.05)  # noqa: E731
    guard.install()
    started = time.monotonic()
    assert audition(function, lambda: None)[1]
    assert time.monotonic() - started < 15


def test_running_out_of_time_is_not_a_clean_bill_of_health(tmp_path):
    slow = "import time\n" + "".join(f"def f{i}(x: int) -> int:\n    time.sleep(0.002)\n    return x + {i}\n" for i in range(30))
    sides = [write(tmp_path / side, slow + total(f"return sum(prices){change}")) for side, change in (("a", ""), ("b", " + 0"))]
    started = time.monotonic()
    result = compare("cart", *sides, limit=4)
    assert time.monotonic() - started < 25
    assert result["verdict"] == "unchecked"
    assert result["functions"]["cart.total"]["outcome"] == "same", "what was edited comes first"
    assert 0 < result["unreached"] < 31
    text = render(result)
    assert text.startswith("Ran out of time")
    assert "No differences" not in text
    assert f"Not reached in time: {result['unreached']} functions" in text


def test_a_difference_found_in_time_is_still_reported(tmp_path):
    sides = [write(tmp_path / str(i), TOTAL.replace("sum(prices)", f"sum(prices) + {i}")) for i in (0, 1)]
    result = compare("cart", *sides, limit=1.5)
    assert result["verdict"] == "changed"


def test_an_edited_constructor_reaches_every_method(changed):  # noqa: F811
    result = changed(CART, CART.replace("self.items = items", "self.items = items[:]\n        self.items.sort()"))
    assert result["functions"]["cart.Cart.total"]["inputs"] > 100, "not just the short look"

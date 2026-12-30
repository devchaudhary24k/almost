import json
import sys
import time

import pytest

from almost_laws.answers import show
from almost_laws.diff import Side, compare
from almost_laws.screen import render
from almost_laws.survey import SurveyError, survey

TOTAL = "def total(prices: list[int]) -> int:\n    return sum(prices)\n"
CODEC = """
def encode(n: int) -> str:
    return f"n:{n}:{abs(n) % 7}"
def decode(s: str) -> int:
    tag, n, check = s.split(":")
    if tag != "n" or abs(int(n)) % 7 != int(check):
        raise ValueError(s)
    return int(n)
"""


def total(body):
    return f"def total(prices: list[int]) -> int:\n    {body}\n"


def write(root, files):
    for name, text in ({"cart.py": files} if isinstance(files, str) else files).items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return Side(path=[root])


@pytest.fixture
def changed(tmp_path):
    def run(before, after, module="cart"):
        sides = write(tmp_path / "old", before), write(tmp_path / "new", after)
        result = compare(module, *sides, tries=300, patience=3)
        assert json.loads(json.dumps(result)) == result
        print(render(result))
        return result

    return run


def test_a_broken_promise_shows_real_values(changed):
    result = changed(TOTAL, total("return sum(prices) - (prices[0] // 10 if prices else 0)"))
    [law] = result["broken"]
    assert (law["shape"], law["input"]) == ("order-blind", ["[-1, 0]"])
    assert law["calls"][0] == {"call": "total([-1, 0])", "before": "-1", "after": "0"}
    assert law["after"]["told"] == law["before"]["told"] > 30, "a comparison never stops early"
    text = render(result)
    assert text.startswith("1 promise broke. Is this intended?")
    assert "cart.total: the order of items now changes the result" in text


def test_a_harmless_refactor_is_quiet(changed):
    result = changed(TOTAL, total("return sum(sorted(prices))"))
    assert result["verdict"] == "same"
    text = render(result)
    assert text.startswith("No differences found in the 1 function we could check (1 edited).")
    assert "same answer on all 300 inputs, 3 laws still hold" in text


@pytest.mark.parametrize(
    ("body", "example"),
    [
        ("return sum(prices) + 1", ("total([])", "0", "1")),
        ("sum(prices)", ("total([])", "0", "None")),
        ("raise ValueError", ("total([])", "0", "raises ValueError")),
        ("if min(prices, default=0) < 0: raise ValueError\n    return sum(prices)", ("total([-1])", "-1", "raises ValueError")),
    ],
)
def test_different_answers_are_reported_even_when_no_law_breaks(changed, body, example):
    result = changed(TOTAL, total(body))
    about = result["functions"]["cart.total"]
    assert result["verdict"] == about["outcome"] == "changed"
    assert tuple(about["example"].values()) == example
    assert result["broken"] == []


def test_a_round_trip_sees_what_answers_alone_cannot(changed):
    result = changed(CODEC, CODEC.replace("return int(n)", "return abs(int(n))"))
    assert result["functions"]["cart.decode"]["differ"] == 0
    [law] = result["broken"]
    assert law["calls"] == [
        {"call": "encode(-1)", "before": "'n:-1:1'", "after": "'n:-1:1'"},
        {"call": "decode('n:-1:1')", "before": "-1", "after": "1"},
    ]


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        ("while True: pass", "too slow"),
        ("return sum(range(10**12))", "got stuck"),
        ("import os; os._exit(1)", "crashed the process"),
        ("import sys; sys.exit()", "exits the program"),
        ("open('x', 'w')", "touches the outside world (open)"),
        ("import random; return random.random()", "gives a different answer each time"),
        pytest.param(
            "return len(bytearray(3 << 30))",
            "runs out of memory",
            marks=pytest.mark.skipif(sys.platform != "linux", reason="macOS does not enforce the limit"),
        ),
    ],
)
def test_a_function_that_stops_working_is_lost(changed, body, reason):
    result = changed(TOTAL, total(body))
    assert result["verdict"] == "broken"
    assert result["functions"]["cart.total"]["outcome"] == "lost"
    assert result["functions"]["cart.total"]["reason"] == reason
    assert "1 function can no longer be checked. Is this intended?" in render(result)


def test_a_vanished_function_is_reported(changed):
    result = changed(TOTAL + "def twice(x: int) -> int:\n    return x * 2\n", TOTAL)
    assert result["functions"]["cart.twice"]["outcome"] == "gone"
    assert render(result).startswith("1 function is gone. Is this intended?")


def test_a_function_replaced_by_something_we_cannot_judge_is_not_called_gone(changed):
    result = changed(TOTAL, "total = sum\n")
    assert result["verdict"] == "unchecked"
    assert result["functions"]["cart.total"]["reason"] == "no longer a plain function defined in this package"


def test_a_submodule_that_no_longer_imports_is_reported(changed):
    before = {"cart/__init__.py": "", "cart/money.py": TOTAL}
    result = changed(before, before | {"cart/money.py": "import nope_missing\n" + TOTAL})
    assert result["functions"]["cart.money.total"]["outcome"] == "lost"
    text = render(result)
    assert text.startswith("1 module no longer imports. Is this intended?")
    assert "No module named 'nope_missing'" in text


def test_adding_a_cache_hides_nothing(changed):
    before = "def square(x: int) -> int:\n    return x * x\n"
    after = "from functools import lru_cache\n@lru_cache\ndef square(x: int) -> int:\n    return x * x if x != 1 else 7\n"
    assert changed(before, after)["functions"]["cart.square"]["example"]["call"] == "square(1)"


def test_adding_a_reexport_hides_nothing(changed):
    before = {"cart/__init__.py": "", "cart/money.py": TOTAL}
    after = {"cart/__init__.py": "from cart.money import total\n", "cart/money.py": total("return prices[0] if prices else 0")}
    result = changed(before, after)
    assert [law["shape"] for law in result["broken"]] == ["order-blind"]
    assert list(result["functions"]) == ["cart.money.total"]


def test_dropping_an_unused_import_is_not_a_loss(changed):
    before = {"cart/__init__.py": "", "cart/money.py": TOTAL, "cart/shop.py": "from cart.money import total\n"}
    assert changed(before, before | {"cart/shop.py": ""})["verdict"] == "same"


def test_one_argument_order_that_raises_is_reported(changed):
    before = "def pick(a: int, b: int) -> int:\n    return max(a, b)\n"
    after = "def pick(a: int, b: int) -> int:\n    if a > b: raise ValueError\n    return max(a, b)\n"
    result = changed(before, after)
    assert result["functions"]["cart.pick"]["example"]["after"] == "raises ValueError"
    assert result["broken"] or result["quiet"]


def test_a_nearly_held_law_that_gets_worse_is_reported(changed):
    before = total("return sum(prices) + (prices[0] if len(prices) == 2 and prices[0] > 5 else 0)")
    [law] = changed(before, total("return sum(prices) + (prices[0] if prices else 0)"))["broken"]
    assert 0 < law["before"]["broke"] < law["after"]["broke"]
    assert law["calls"][0]["before"] == law["calls"][1]["before"], "it held on this input before"


def test_a_partner_that_got_slow_makes_a_law_quiet(changed):
    after = CODEC.replace(
        "def decode(s: str) -> int:\n", "def decode(s: str) -> int:\n    if s == 'n:255:3':\n        while True: pass\n"
    )
    result = changed(CODEC, after)
    assert result["verdict"] in ("changed", "broken")
    assert not render(result).startswith("No differences")


def test_nothing_to_check_never_looks_like_success(changed):
    result = changed("def f(a, b, c, d): return a\n", "def f(a, b, c, d): return b\n")
    assert result["verdict"] == "unchecked"
    text = render(result)
    assert text.startswith("Could not check this change.")
    assert "Not checked: 1\n  cart.f" in text


def test_no_comparison_is_not_no_change(changed):
    result = changed("import nope_missing\n", TOTAL)
    assert result["verdict"] == "no comparison"
    assert "nope_missing" in render(result)
    assert changed(TOTAL, "import nope_missing\n")["verdict"] == "broken"


def test_both_sides_work_in_the_same_place(changed):
    text = "import os\ndef where(x: str) -> str:\n    return os.path.abspath(x)\n"
    assert changed(text, text)["verdict"] == "same"


def test_refuses_to_compare_an_installed_copy(changed):
    result = changed({"other.py": ""}, {"other.py": ""}, module="colorsys")
    assert result["verdict"] == "no comparison"
    assert "Python found another copy" in result["reason"]


def test_another_revision_of_almost_can_be_surveyed(tmp_path):
    files = {"almost_laws/__init__.py": "", "almost_laws/cli.py": "def marker(x: int) -> int:\n    return x + 1\n"}
    assert survey("almost_laws", write(tmp_path, files).path, tries=50)["functions"] == ["almost_laws.cli.marker"]


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("import sys; sys.exit()", "SystemExit"),
        ("while True: pass", "got stuck when imported"),
        ("open('x', 'w')", "touches the outside world when imported (open)"),
    ],
)
def test_a_bad_submodule_does_not_end_the_survey(tmp_path, text, reason):
    side = write(tmp_path, {"cart/__init__.py": "", "cart/money.py": TOTAL, "cart/run.py": text})
    report = survey("cart", side.path, tries=50, patience=0.3)
    assert report["functions"] == ["cart.money.total"]
    assert reason in report["skipped"]["cart.run"]


def test_a_package_that_copes_with_a_read_only_machine_still_imports(tmp_path):
    text = (
        "import ctypes, os\nctypes.CDLL(None)\nos.environ['X'] = '1'\ntry:\n    os.mkdir('y')\nexcept OSError:\n    pass\n"
        + TOTAL
    )
    assert survey("cart", write(tmp_path, text).path, tries=50)["functions"] == ["cart.total"]


@pytest.mark.parametrize(
    "call",
    [
        "os.chdir('/')",
        "os.mkfifo(OUT)",
        "open(3).close()",
        "os.mknod(OUT)",
        "threading.Thread(target=late).start()",
        "threading.Thread(target=lambda: open(OUT, 'w')).start()",
        "multiprocessing.get_context('spawn').Process(target=print).start()",
    ],
)
def test_the_guard_refuses(tmp_path, call):
    out = tmp_path / "out"
    late = "def late():\n    time.sleep(0.3)\n    open(OUT, 'w')\n"
    text = f"import multiprocessing, os, threading, time\nOUT = {str(out)!r}\n{late}"
    text += f"def bad(x: int) -> int:\n    {call}\n    return x\n"
    slow = "def patient(x: str) -> str:\n    time.sleep(0.003)\n    return x + 'a'\n"
    report = survey("cart", write(tmp_path / "src", text + slow).path, tries=30)
    assert "cart.bad" in report["skipped"]
    assert "cart.patient" not in report["skipped"], "the innocent are not blamed"
    assert not out.exists()


def test_a_large_module_fits(tmp_path):
    many = "".join(f"def a_function_with_quite_a_long_name_{i:04}(x: int) -> int:\n    return x\n" for i in range(2500))
    side = write(tmp_path, many + "import os\ndef zz(x: int) -> int:\n    os._exit(1)\n")
    with pytest.raises(SurveyError, match="stop here"):
        from almost_laws import survey as module

        real, module.laws = module.laws, lambda _: (_ for _ in ()).throw(SurveyError("stop here"))
        try:
            survey("cart", side.path, tries=1)
        finally:
            module.laws = real


def test_both_versions_are_asked_about_constants_from_either(changed):
    after = total("if len(prices) > 12: return prices[0]\n    return sum(prices)")
    for versions in ((TOTAL, after), (after, TOTAL)):
        about = changed(*versions)["functions"]["cart.total"]
        assert about["outcome"] == "changed"
        assert about["example"]["call"].count(",") == 12


def test_a_law_about_two_kinds_of_argument(changed):
    cut = "def cut(text: str, size: int) -> str:\n    return text[:abs(size)]\n"
    result = changed(cut, cut.replace("return text", "return '.' + text"))
    [law] = [law for law in result["broken"] if law["shape"] == "settles"]
    assert law["kind"] == "str, int"


def test_the_reason_a_function_was_not_checked_is_given(changed):
    text = "from pathlib import Path\ndef price(x: Path): return {}\n"
    result = changed(text.format("x"), text.format("-x"))
    assert result["functions"]["cart.price"]["reason"] == "x wants pathlib.Path"
    assert "x wants pathlib.Path" in render(result)


def test_a_change_behind_an_optional_argument_is_reported(changed):
    before = "def cut(text: str, size: int = 3) -> str:\n    return text[:size]\n"
    result = changed(before, before.replace("return text[:size]", "return text[:size] if size == 3 else text"))
    example = result["functions"]["cart.cut"]["example"]
    assert "size=" in example["call"] and example["before"] != example["after"]


def test_huge_and_just_below_round_numbers_are_tried(changed):
    before = "def show(value: float) -> str:\n    return f'{value:.1f}'\n"
    after = before.replace("return", "if value > 1e20: return 'big'\n    return")
    assert changed(before, after)["verdict"] == "changed"
    after = before.replace("return", "if 2.99 < abs(value) % 10 < 3: return 'carry'\n    return")
    assert changed(before, after)["verdict"] == "changed"


def test_an_optional_argument_that_breaks_a_function_does_not_hide_it(changed):
    before = "import os\ndef size(n: int, digits: int = 0) -> int:\n    if digits: os._exit(1)\n    return n\n"
    assert changed(before, before.replace("return n", "return n + 1"))["functions"]["cart.size"]["outcome"] == "changed"


def test_an_optional_argument_that_starts_working_is_reported_and_a_new_one_is_not(changed):
    before = "def cut(text: str, strict: bool = False) -> str:\n    if strict: raise KeyError\n    return text\n"
    assert "strict=True" in changed(before, before.replace("raise KeyError", "pass"))["functions"]["cart.cut"]["example"]["call"]
    assert changed(before, before.replace("= False)", "= False, loud: bool = False)"))["verdict"] == "same"


def test_a_function_that_was_slow_already_is_not_lost(changed):
    before = "import time\ndef wait(x: int) -> int:\n    if x % 400 == 7: time.sleep(9)\n    return x\n"
    result = changed(before, before.replace("% 400", "% 3"))["functions"]["cart.wait"]
    assert (result["outcome"], result["reason"]) == ("unchecked", "too slow")
    healthy = before.replace("x % 400 == 7", "False")
    assert changed(healthy, before.replace("% 400 == 7", "% 3 == 1"))["functions"]["cart.wait"]["outcome"] == "lost"


def test_a_very_long_number_is_quickly_read():
    started = time.monotonic()
    assert show("1" * 100_000).startswith("'111")
    assert time.monotonic() - started < 1

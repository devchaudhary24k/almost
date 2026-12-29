"""Shortcuts must not change results."""

import copy
import random

import pytest

from almost_laws import guard
from almost_laws.diff import Side, _Comparison, _promised, compare
from almost_laws.worker import Worker


@pytest.fixture(autouse=True, scope="module")
def guarded():
    guard.install()  # as in the benchmark, which compares in a process that also calls strangers' functions


# `decode` works on random text, so it only fails once a law feeds it what `encode` made.
FRAGILE = """
import os
def encode(n: int) -> str:
    return f"n:{n}"
def decode(s: str) -> int:
    if s[:2] == "n:" and s[2:3] == "-":
        CRASH
    return int(s[2:]) if s.startswith("n:") else len(s)
def size(s: str) -> int:
    return len(s) + s.count("a")
"""


@pytest.mark.parametrize(
    ("sides", "verdict", "outcome"),
    [
        (("pass", "os._exit(1)"), "broken", "lost"),
        (("os._exit(1)", "pass"), "same", "unchecked"),
        (("pass", "return 7"), "broken", "same"),
        (("pass", "pass"), "same", "same"),
    ],
)
def test_looking_ahead_finds_what_asking_one_by_one_finds(tmp_path, monkeypatch, sides, verdict, outcome):
    for name, crash in zip(("old", "new"), sides, strict=True):
        (tmp_path / name).mkdir()
        (tmp_path / name / "cart.py").write_text(FRAGILE.replace("CRASH", crash))

    def run():
        return compare("cart", Side([tmp_path / "old"]), Side([tmp_path / "new"]), tries=300)

    ahead = run()
    assert (ahead["verdict"], ahead["functions"]["cart.decode"]["outcome"]) == (verdict, outcome), ahead["reason"]
    monkeypatch.setattr(_Comparison, "look_ahead", lambda self, questions: [(law, None, None) for law in questions])
    assert ahead == run()


@pytest.mark.parametrize("percent", [0, 1, 10, 19, 20, 21, 25, 40, 90])
def test_giving_up_early_never_drops_a_promise(percent):
    rng = random.Random(percent)
    bad = {n for n in range(-10_000, 10_001) if rng.random() * 100 < percent}
    worker = Worker(None)
    worker.beat = lambda: None
    worker.functions["m.f"] = lambda x: 1 // (x not in bad)
    questions = {"kinds": ("int",), "tries": 1000, "seed": 0, "constants": ()}
    short, full = (worker.verdicts("never crashes", ["m.f"], stop, **questions)["marks"] for stop in (True, False))
    assert _promised(short) == _promised(full)
    assert short == full if _promised(full) else full.startswith(short)
    if percent >= 40:
        assert len(short) < 600


@pytest.mark.parametrize("args", [(1, "a"), ([1, 2],), ({"a": 1},), ([[1], [2]],), ([1], [1]), ({"a": [1]},)])
def test_a_private_copy_is_equal_and_shares_nothing_that_can_change(args):
    ours = guard._copy(args)
    assert ours == copy.deepcopy(args)
    for mine, theirs in zip(ours, args, strict=True):
        if isinstance(theirs, (list, dict)):
            assert mine is not theirs
            inside = (
                zip(mine, theirs, strict=True) if isinstance(theirs, list) else zip(mine.values(), theirs.values(), strict=True)
            )
            assert not any(a is b for a, b in inside if isinstance(b, list))


def test_two_arguments_that_are_one_list_stay_one_list():
    items = [1]
    a, b = guard._copy((items, items))
    assert a is b is not items

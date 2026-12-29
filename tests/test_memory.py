import sys

import pytest

from almost_laws.diff import Side, compare
from almost_laws.memory import Memory

CODE = """
RULES = {"a": [1]}
COUNT = 0
class Loader:
    kinds = ["x"]
    limit = 5
shared = Loader()
def register(name: str) -> int:
    global COUNT
    COUNT += 1
    RULES[name] = [2]
    RULES["a"].append(3)
    Loader.kinds.append(name)
    Loader.limit = COUNT
    Loader.extra = name
    shared.own = name
    return len(name)
def load(x: str) -> int:
    return len(RULES) + len(RULES["a"]) + len(Loader.kinds) + Loader.limit + len(x) * EDIT
"""


@pytest.fixture
def package(tmp_path, monkeypatch):
    (tmp_path / "keeper.py").write_text(CODE.replace("EDIT", "1"))
    monkeypatch.syspath_prepend(tmp_path)
    monkeypatch.delitem(sys.modules, "keeper", raising=False)
    import keeper

    return keeper


def test_restores_what_a_function_changed(package):
    memory = Memory("keeper")
    assert not memory.restore()
    before = package.load("")
    package.register("b")
    assert package.load("") != before
    assert memory.restore()
    assert package.load("") == before
    assert package.RULES == {"a": [1]} and package.COUNT == 0
    assert not hasattr(package.Loader, "extra") and not hasattr(package.shared, "own")
    assert not memory.restore()


def test_a_function_that_changes_the_package_does_not_spoil_a_comparison(tmp_path):
    for name, edit in (("old", "1"), ("new", "2")):
        (tmp_path / name).mkdir()
        (tmp_path / name / "keeper.py").write_text(CODE.replace("EDIT", edit))
    result = compare("keeper", Side([tmp_path / "old"]), Side([tmp_path / "new"]), tries=100)
    assert result["functions"]["keeper.load"]["example"] == {"call": "load('a')", "before": "9", "after": "10"}

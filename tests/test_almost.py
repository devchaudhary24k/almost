import random
from pathlib import Path

import pytest

from almost_laws.survey import SurveyError, survey
from almost_laws.values import cases, shrink

HERE = str(Path(__file__).parent)


@pytest.fixture(scope="module")
def zoo():
    return survey("zoo", [HERE], tries=600, patience=3)


def status(report, shape, *functions):
    found = [law for law in report["laws"] if law["shape"] == shape and law["functions"] == [f"zoo.{f}" for f in functions]]
    return found[0]["status"] if found else None


def test_finds_laws_that_hold(zoo):
    assert status(zoo, "idempotent", "squeeze") == "held"
    assert status(zoo, "involution", "flip") == "held"
    assert status(zoo, "round trip", "pack", "unpack") == "held"
    assert status(zoo, "commutative", "merge") == "held"
    assert status(zoo, "associative", "merge") == "held"


def test_the_month_law_almost_holds(zoo):
    [law] = [law for law in zoo["laws"] if law["functions"] == ["zoo.next_month", "zoo.last_month"]]
    assert law["status"] == "almost"
    assert 0 < law["broke"] < law["told"]


def test_notices_a_modified_argument(zoo):
    assert status(zoo, "leaves input alone", "grab") == "broken"


def test_a_crash_is_a_broken_promise(zoo):
    [law] = [law for law in zoo["laws"] if law["functions"] == ["zoo.biggest"] and law["shape"] == "never crashes"]
    assert law["status"] in ("almost", "broken")
    assert law["counterexample"] == ["[]"]


def test_drops_functions_that_reach_outside_even_when_they_hide_it(zoo):
    assert "os.remove" in zoo["skipped"]["zoo.shout"]
    assert not any("zoo.shout" in law["functions"][0] for law in zoo["laws"])


def test_survives_a_function_that_hangs(zoo):
    assert zoo["skipped"]["zoo.stall"] == "got stuck"
    assert status(zoo, "round trip", "unpack", "pack") == "held"


def test_same_questions_every_time():
    assert list(cases(("str", "int"), 50, 0)) == list(cases(("str", "int"), 50, 0))


def test_shrinks_to_something_readable():
    rng = random.Random(1)
    noisy = [rng.randint(-10_000, 10_000) for _ in range(6)] + [77]
    assert shrink((noisy,), lambda args: any(n > 9 for n in args[0])) == ([10],)


def test_says_why_it_could_not_import():
    with pytest.raises(SurveyError, match="No module named"):
        survey("no_such_module_here")


def test_finds_the_base64_trap_unaided():
    report = survey("base64", tries=1000)
    [law] = [law for law in report["laws"] if law["statement"] == "b64decode(urlsafe_b64encode(x)) == x"]
    assert law["status"] == "almost"
    assert len(eval(law["counterexample"][0])) == 1


def test_every_function_is_judged_skipped_or_explained():
    for module in ("colorsys", "bisect"):
        report = survey(module, tries=50)
        judged = {law["functions"][0] for law in report["laws"]}
        assert judged | set(report["skipped"]) | set(report["unjudged"]) == set(report["functions"])

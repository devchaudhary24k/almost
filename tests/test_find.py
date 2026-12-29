from almost_laws.find import summarize


def law(shape, function, status="held", kind="list[int]", **more):
    broke = {"held": 0, "almost": 1, "broken": 30}[status]
    functions = [f"m.{name}" for name in function.split()]
    counterexample = ["[0, 1]"] if broke else None
    fields = {"shape": shape, "functions": functions, "kind": kind, "status": status, "statement": f"{shape} {function}"}
    return {**fields, "told": 100, "broke": broke, "counterexample": counterexample, **more}


def text(*laws):
    return summarize({"module": "m", "laws": list(laws)})


def test_names_the_odd_one_out():
    printed = text(*(law("order-blind", f) for f in ("mean", "median", "stdev")), law("order-blind", "mode", "broken"))
    assert "true for 3: mean, median, stdev" in printed
    assert "but not mode: failed 30 of 100, smallest: [0, 1]" in printed


def test_an_exception_needs_a_rule():
    assert "but not" not in text(*(law("order-blind", f) for f in "ab"), law("order-blind", "c", "broken"))


def test_expected_laws_are_news_only_when_broken():
    printed = text(law("never crashes", "calm"), law("leaves input alone", "sorts", "broken"))
    assert "never crashes calm" not in printed and '1 "never crashes"' in printed
    assert "leaves input alone sorts" in printed


def test_a_list_function_fed_a_string_is_hidden_but_its_near_misses_are_not():
    printed = text(
        law("order-blind", "low"), law("idempotent", "low", kind="str"), law("case-blind", "low", "almost", kind="str")
    )
    assert "idempotent low" not in printed
    assert "case-blind low" in printed


def test_one_trap_seen_through_two_decoders_is_one_finding():
    printed = text(*(law("round trip", f"url {back}", "almost", "bytes") for back in ("decode", "standard")))
    assert "Look here first: 1" in printed
    assert "same with standard" in printed


def test_interchangeable_round_trips_share_a_line():
    printed = text(*(law("round trip", pair, kind="bytes") for pair in ("e d", "e d2", "e2 d", "e2 d2", "z unz")))
    assert "e or e2, then d or d2" in printed
    assert "z, then unz" in printed


def test_pairs_are_listed_under_their_own_law():
    printed = text(law("same answer", "load read"), law("same answer", "a b"))
    assert "f(x) == g(x)" in printed and "g(f(x)) == x" not in printed
    assert "load, and read" in printed

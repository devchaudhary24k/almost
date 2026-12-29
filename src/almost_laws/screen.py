"""Show a comparison to someone with two minutes."""

from almost_laws.diff import OUT_OF_TIME

BROKE = {
    "never crashes": "now crashes on some inputs",
    "idempotent": "doing it twice is no longer the same as doing it once",
    "involution": "doing it twice no longer gives back the original",
    "order-blind": "the order of items now changes the result",
    "case-blind": "upper and lower case now give different results",
    "space-blind": "spaces around the text now change the result",
    "keeps length": "the result no longer has the length of the input",
    "monotone": "a larger input no longer means a larger result",
    "leaves input alone": "now modifies its argument",
    "commutative": "swapping the arguments now changes the result",
    "associative": "grouping now changes the result",
    "self-merge": "combining a value with itself no longer gives that value",
    "round trip": "the round trip no longer gives back the original",
}
MOST = 3  # of anything that broke
MOST_NAMES = 10
WIDEST = 60


def render(result: dict) -> str:
    if result["verdict"] == "no comparison":
        return f"No comparison was made.\n\n  {_line(result['reason'])}\n\nThis says nothing about the change.\n"
    if result["reason"]:
        title = f"{result['module']} no longer imports. Is this intended?"
        return f"{title}\n\n  {_line(result['reason'])}\n\nNothing else could be checked.\n"
    functions = result["functions"]
    by = {outcome: [n for n, f in functions.items() if f["outcome"] == outcome] for outcome in ("lost", "gone", "changed", "new")}
    checked = [n for n, f in functions.items() if f["outcome"] in ("same", "changed", "laws only")]
    modules = {name: about["after"] for name, about in result["modules"].items() if about["lost"]}
    lost = [n for n in by["lost"] if n.rpartition(".")[0] not in modules]
    explained = {*by["changed"], *by["lost"]}
    quiet = [law for law in result["quiet"] if explained.isdisjoint(law["functions"])]
    broken = sorted(result["broken"], key=lambda law: not any(functions[n]["edited"] for n in law["functions"]))

    counts = [
        _count(len(broken), "promise broke", "promises broke"),
        _count(len(modules), "module no longer imports", "modules no longer import"),
        _count(len(lost), "function can no longer be checked", "functions can no longer be checked"),
        _count(len(by["gone"]), "function is gone", "functions are gone"),
        _count(len(quiet), "promise can be tested on fewer inputs", "promises can be tested on fewer inputs"),
    ]
    if not any(counts):
        counts = [_count(len(by["changed"]), "function gives different answers", "functions give different answers")]
    edited = sum(functions[n]["edited"] for n in checked)
    if any(counts):
        blocks = [f"{', '.join(filter(None, counts))}. Is this intended?"]
    elif result["verdict"] == "same":
        blocks = [
            f"No differences found in the {_count(len(checked), 'function', 'functions')} we could check ({edited} edited)."
        ]
    elif result["unreached"] or result["unasked"]:
        blocks = ["Ran out of time, so this is not a clean bill of health."]
        if checked:
            blocks.append(
                f"No difference so far in the {_count(len(checked), 'function', 'functions')} we got to ({edited} edited)."
            )
    elif result["edited"]:
        blocks = ["This change edited code, but none of it could be checked."]
        if checked:
            blocks.append(f"The {_count(len(checked), 'function', 'functions')} we could check did not change, nor run what did.")
    else:
        blocks = ["Could not check this change."]

    blocks += _most([_law(law) for law in broken])
    if modules:
        blocks.append(_table([(name, _line(reason)) for name, reason in modules.items()], MOST_NAMES))
    if lost:
        blocks.append(_table([(name, functions[name]["reason"]) for name in lost], MOST_NAMES))
    if by["gone"]:
        blocks.append(_table([(name, functions[name]["reason"] or "gone") for name in by["gone"]], MOST_NAMES))
    blocks += _most([_law(law) for law in quiet])
    if by["changed"]:
        blocks.append("Different answers:" if not broken else "Also changed:")
        blocks += _most([_answers(name, functions[name]) for name in by["changed"]])

    if not any(counts) and edited:
        rows = [(n, _still(functions[n])) for n in checked if functions[n]["edited"]]
        blocks.append(_table(rows, MOST_NAMES))
    unchecked = [(n, f["reason"]) for n, f in functions.items() if f["outcome"] == "unchecked" and f["edited"]]
    others = sum(f["outcome"] == "unchecked" and not f["edited"] and f["reason"] != OUT_OF_TIME for f in functions.values())
    unchecked += [(n, "new, so there is nothing to compare it with") for n in by["new"]]
    unchecked += [(n, _line(m["after"] or m["before"])) for n, m in result["modules"].items() if not m["lost"]]
    listed = {*functions, *result["modules"]}
    rest = [name for name, ran in result["edited"].items() if not ran and name not in listed]
    unchecked += [(name, "edited, but we did not see it run") for name in rest]
    if unchecked:
        blocks.append(f"Not checked: {len(unchecked)}\n" + _table(unchecked, MOST_NAMES))
    if others:
        blocks.append(
            f"{'Also not' if unchecked else 'Not'} checked: {_count(others, 'function', 'functions')} this change did not edit."
        )
    if result["unreached"]:
        blocks.append(
            f"Not reached in time: {_count(result['unreached'], 'function', 'functions')}. What the change edited came first."
        )
    if result["unasked"]:
        blocks.append(f"Not asked in time: {_count(result['unasked'], 'law', 'laws')}.")
    if checked:
        blocks.append("This is evidence, not proof." + (" Review what was not checked yourself." if unchecked else ""))
    return "\n\n".join(blocks) + "\n"


def _count(number: int, one: str, many: str) -> str:
    return f"{number} {one if number == 1 else many}" if number else ""


def _line(text: str) -> str:
    """One line, and nothing that could act on a terminal: error messages come from the code under test."""
    words = " ".join(text.split())
    return "".join(c if c.isprintable() else "?" for c in words)[:300]


def _most(blocks: list[str]) -> list[str]:
    rest = len(blocks) - MOST
    return blocks[:MOST] + ([f"  ... and {rest} more."] if rest > 0 else [])


def _table(rows: list[tuple[str, str]], most: int) -> str:
    width = max(len(name) for name, _ in rows[:most])
    lines = [f"  {name:{width}}  {text}" for name, text in rows[:most]]
    return "\n".join(lines + ([f"  ... and {len(rows) - most} more."] if len(rows) > most else []))


def _law(law: dict) -> str:
    names = " and ".join(law["functions"])
    before, after = law["before"], law["after"]
    if not law["newly_fails"]:
        title = f"{names}: we can no longer tell whether {law['statement']}"
        ending = f"  Before: {before['told']} inputs could test it.\n  After:  {after['told']} can."
    else:
        title = f"{names}: {BROKE.get(law['shape'], 'no longer true: ' + law['statement'])}"
        was = f"failed on {before['broke']} of {before['told']}" if before["broke"] else f"held on all {before['told']}"
        same = "the same " if law["same_inputs"] else ""
        ending = f"  Before: {was} inputs that could test it.\n  After:  fails on {after['broke']} of {same}{after['told']}."
    return f"{title}\n\n{_calls(law['calls'])}\n\n{ending}"


def _answers(name: str, about: dict) -> str:
    title = f"{name}: a different answer on {about['differ']} of {about['inputs']} inputs"
    return f"{title}\n\n{_calls([about['example']])}" if about["example"] else title


def _still(about: dict) -> str:
    parts = []
    if about["outcome"] == "same":
        text = f"same answer on all {about['inputs'] - about['unclear']} inputs"
        parts.append(text + (f" (on {about['raised']} both raise an error)" if about["raised"] else ""))
    if about["laws"]:
        parts.append(f"{about['laws']} {'law still holds' if about['laws'] == 1 else 'laws still hold'}")
    return ", ".join(parts)


def _calls(calls: list[dict]) -> str:
    rows = [("", "before", "after")]
    for call in calls:
        rows.append((_cut(call["call"]), *_cut_apart(call["before"] or "(not asked)", call["after"] or "(not asked)")))
    widths = [max(len(row[i]) for row in rows) for i in (0, 1)]
    return "\n".join(f"  {a:{widths[0]}}  {b:{widths[1]}}  {c}".rstrip() for a, b, c in rows)


def _cut(text: str) -> str:
    return text if len(text) <= WIDEST else text[: WIDEST - 3] + "..."


def _cut_apart(a: str, b: str) -> tuple[str, str]:
    """Shorten both, keeping the first place where they differ in view."""
    if max(len(a), len(b)) <= WIDEST:
        return a, b
    same = next((i for i, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), min(len(a), len(b)))
    start = max(0, same - 10) if a != b and same > WIDEST - 10 else 0
    return tuple(_cut(("..." if start else "") + text[start:]) for text in (a, b))

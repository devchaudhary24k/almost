"""Turn a survey into something worth reading: group the laws, name the odd ones out, hide the dull ones."""

from collections import Counter

from almost_laws.shapes import SHAPES

STATEMENTS = {shape.name: shape.statement for shape in SHAPES}
PAIRS = {shape.name for shape in SHAPES if shape.pair}
EXPECTED = ("never crashes", "leaves input alone")  # news only when broken


def describe(law: dict) -> str:
    text = f"{law['statement']}    [{law['kind']}]"
    if law["status"] == "held":
        return f"{text}\n    held {law['told']} times"
    return f"{text}\n    {_failure(law)}"


def _failure(law: dict) -> str:
    return f"failed {law['broke']} of {law['told']}, smallest: {', '.join(law['counterexample'])}"


def summarize(report: dict) -> str:
    laws = report["laws"]
    takes_lists = {law["functions"][0] for law in laws if law["kind"].startswith("list")}

    def short(function: str) -> str:
        return function.removeprefix(f"{report['module']}.")

    def dull(law: dict) -> str | None:
        """Why a law that held is not worth a line."""
        if law["shape"] in EXPECTED:
            return f'"{STATEMENTS[law["shape"]].removeprefix("f(x) ")}"'
        if law["shape"] not in PAIRS and not law["kind"].startswith("list") and law["functions"][0] in takes_lists:
            return "about strings, bytes or dicts given to a function that takes lists"
        return None

    suspects: dict[tuple, list[dict]] = {}  # the same failure, seen through several decoders, is one finding
    groups: dict[tuple, list[dict]] = {}
    hidden: Counter = Counter()
    for law in laws:
        if law["status"] == "almost" or (law["status"] == "broken" and law["shape"] in EXPECTED):
            twin = law["functions"][0] if law["shape"] in PAIRS else tuple(law["functions"])
            failure = (law["shape"], law["kind"], twin, law["broke"], law["told"], tuple(law["counterexample"]))
            suspects.setdefault(failure, []).append(law)
        elif law["status"] == "held":
            if reason := dull(law):
                hidden[reason] += 1
            else:
                groups.setdefault((law["shape"], law["kind"]), []).append(law)

    lines = [f"Look here first: {len(suspects)}", ""]
    for first, *others in suspects.values():
        lines.append(f"  {first['statement']}    [{first['kind']}]")
        lines.append(f"    {_failure(first)}")
        if others:
            lines.append(f"    same with {', '.join(short(law['functions'][1]) for law in others)}")
        lines.append("")

    lines += [f"Laws: {sum(map(len, groups.values()))}", ""]
    for (shape, kind), held in groups.items():
        if len(held) == 1:
            lines += [f"  {describe(held[0])}", ""]
            continue
        if shape in PAIRS:
            lines += _partners(held, shape, kind, short)
            continue
        odd = [law for law in laws if (law["shape"], law["kind"]) == (shape, kind) and law["status"] != "held"]
        if len(held) < 3 or len(odd) * 3 > len(held):
            odd = []  # an exception is only interesting when most others obey
        lines.append(f"  {STATEMENTS[shape]}    [{kind}]")
        lines.append(f"    true for {len(held)}: {', '.join(short(law['functions'][0]) for law in held)}")
        lines += [f"    but not {short(law['functions'][0])}: {_failure(law)}" for law in odd]
        lines += [f"    held at least {min(law['told'] for law in held)} times each", ""]

    if hidden:
        lines += ["Not shown (--all shows them):", *(f"  {count} {reason}" for reason, count in hidden.items()), ""]
    return "\n".join(lines)


def _partners(held: list[dict], shape: str, kind: str, short) -> list[str]:
    """`a85encode, then a85decode`. Functions with exactly the same partners share a line."""
    link = "and" if shape == "same answer" else "then"
    partners: dict[str, list[str]] = {}
    for law in held:
        there, back = map(short, law["functions"])
        partners.setdefault(there, []).append(back)
    families: dict[tuple, list[str]] = {}
    for there, backs in partners.items():
        families.setdefault(tuple(backs), []).append(there)
    return [
        f"  {STATEMENTS[shape]}    [{kind}]",
        *(f"    {' or '.join(theres)}, {link} {' or '.join(backs)}" for backs, theres in families.items()),
        f"    held at least {min(law['told'] for law in held)} times each",
        "",
    ]

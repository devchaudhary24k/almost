"""Compare two surveys: which promises changed?"""


def _key(law: dict) -> tuple:
    return law["shape"], tuple(law["functions"]), law["kind"]


def diff(before: dict, after: dict) -> dict[str, list[tuple[dict, dict]]]:
    """Return {"broken": [(old, new)], "gained": [(old, new)]} for laws both surveys could judge."""
    old = {_key(law): law for law in before["laws"]}
    changes: dict = {"broken": [], "gained": []}
    for law in after["laws"]:
        was = old.get(_key(law))
        if was and was["status"] != law["status"]:
            if was["status"] == "held":
                changes["broken"].append((was, law))
            elif law["status"] == "held":
                changes["gained"].append((was, law))
    return changes

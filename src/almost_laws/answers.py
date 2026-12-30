"""Answers as text, so that two processes can compare them without sharing any classes."""

import hashlib
import math
import re
from typing import Any

FLOAT = re.compile(
    r"-?(?<!\d)\d+(?:\.\d+(?:e[+-]?\d+)?|e[+-]?\d+)"
)  # never starts inside a number: 80,000 digits would take a minute
ADDRESS = re.compile(r" at 0x[0-9a-fA-F]{6}")  # different in every process
LONGEST = 2000


class Items(list):
    """The first items of an iterator, which can be read only once."""

    cut = False  # there may be more
    error: Exception | None = None  # what it raised after these


CONTAINERS = (Items, list, tuple, set, frozenset, dict)


def show(value: Any) -> str | None:
    """Text that is equal when the values are. None: this value cannot be compared from outside."""
    try:
        text = _show(value)
    except Exception:
        return None
    if text is None or len(text) <= LONGEST:
        return text
    digest = hashlib.sha256(FLOAT.sub(lambda m: f"{float(m[0]):.9g}", text).encode(errors="replace")).hexdigest()
    return f"{text[:100]}... ({len(text)} characters, {digest[:12]})"


def spell(old: str | dict[str, str], new: str | dict[str, str]) -> list[str]:
    """Two answers as a person should read them. Of two objects, only what differs."""
    names = sorted(old.keys() | new.keys() if isinstance(old, dict) and isinstance(new, dict) else ())
    differ = [name for name in names if name and not (name in old and name in new and alike(old[name], new[name]))]

    def write(answer):
        if isinstance(answer, str):
            return answer
        inside = [f"{name}={answer[name]}" for name in differ or sorted(answer) if name in answer and name]
        return f"{answer['']}({', '.join(inside)})"

    return [write(old), write(new)]


def _show(value: Any) -> str | None:
    kind = type(value)
    if kind in (Items, list, tuple, set, frozenset):
        items = [_show(item) for item in value]
        if None in items:
            return None
        if kind is Items:
            items += [f"raises {type(value.error).__name__}"] if value.error else ["..."] if value.cut else []
            return f"iter([{', '.join(items)}])"
        if kind is list:
            return f"[{', '.join(items)}]"
        if kind is tuple:
            return f"({', '.join(items)}{',' if len(items) == 1 else ''})"
        inside = f"{{{', '.join(sorted(items))}}}" if items else ""
        return inside if kind is set and items else f"{kind.__name__}({inside})"
    if kind is dict:
        pairs = [(_show(key), _show(item)) for key, item in value.items()]
        if any(None in pair for pair in pairs):
            return None
        return f"{{{', '.join(f'{key}: {item}' for key, item in sorted(pairs))}}}"
    text = repr(value)
    if kind.__repr__ is object.__repr__ or ADDRESS.search(text):
        return None
    return text.replace("\n", "\\n")


def reveal(value: Any) -> str | dict[str, str] | None:
    """`show`, or the public attributes of an object that has nothing better to show."""
    text = show(value)
    if text is not None or callable(value) or type(value) in CONTAINERS:
        return text
    slots = [name for base in type(value).__mro__ for name in getattr(base, "__slots__", ())]
    names = sorted({*getattr(value, "__dict__", ()), *slots})
    shown = {name: show(getattr(value, name, None)) for name in names if not name.startswith("_")}
    known = {name: text for name, text in shown.items() if text is not None}
    return known | {"": type(value).__name__} if known else None


def alike(a: str | dict, b: str | dict) -> bool:
    """Equality that forgives float rounding, like `values.same`.

    Objects are compared by the attributes that both sides have. One more or less is seldom anybody's bug.
    """
    if isinstance(a, dict) and isinstance(b, dict):
        return all(alike(a[name], b[name]) for name in a.keys() & b.keys())
    if isinstance(a, dict) or isinstance(b, dict):
        return False
    if a == b:
        return True
    if FLOAT.sub("~", a) != FLOAT.sub("~", b):
        return False
    pairs = zip(FLOAT.findall(a), FLOAT.findall(b), strict=True)
    return all(math.isclose(float(x), float(y), rel_tol=1e-9, abs_tol=1e-12) for x, y in pairs)

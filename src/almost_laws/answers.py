"""Answers as text, so that two processes can compare them without sharing any classes."""

import hashlib
import math
import re
from typing import Any

FLOAT = re.compile(
    r"-?(?<!\d)\d+(?:\.\d+(?:e[+-]?\d+)?|e[+-]?\d+)"
)  # never starts inside a number: 80,000 digits would take a minute
LONGEST = 2000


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


def _show(value: Any) -> str | None:
    kind = type(value)
    if kind in (list, tuple, set, frozenset):
        items = [_show(item) for item in value]
        if None in items:
            return None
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
    if kind.__repr__ is object.__repr__ or " at 0x" in text and kind not in (str, bytes):
        return None
    return text.replace("\n", "\\n")


def alike(a: str, b: str) -> bool:
    """Equality that forgives float rounding, like `values.same`."""
    if a == b:
        return True
    if FLOAT.sub("~", a) != FLOAT.sub("~", b):
        return False
    pairs = zip(FLOAT.findall(a), FLOAT.findall(b), strict=True)
    return all(math.isclose(float(x), float(y), rel_tol=1e-9, abs_tol=1e-12) for x, y in pairs)

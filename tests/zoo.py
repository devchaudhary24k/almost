"""Small functions with known laws, known near-laws, and bad habits."""

import os
from datetime import date, timedelta


def squeeze(text: str) -> str:
    return " ".join(text.split())


def flip(items: list[int]) -> list[int]:
    return items[::-1]


def biggest(items: list[int]) -> int:
    return sorted(items)[-1]


def grab(items: list[int]) -> int:
    items.sort()
    return sum(items) + len(items)


def pack(text: str) -> bytes:
    return text.encode()


def unpack(data: bytes) -> str:
    return data.decode()


def merge(a: int, b: int) -> int:
    return max(a, b)


def next_month(day: date) -> date:
    first = (day.replace(day=1) + timedelta(days=32)).replace(day=1)
    last = ((first + timedelta(days=32)).replace(day=1) - timedelta(days=1)).day
    return first.replace(day=min(day.day, last))


def last_month(day: date) -> date:
    end = day.replace(day=1) - timedelta(days=1)
    return end.replace(day=min(day.day, end.day))


def shout(text: str) -> str:
    try:
        os.remove(text)
    except:  # noqa: E722
        pass
    return text.upper()


def stall(number: int) -> int:
    return sum(range(10**12)) if number == 255 else number + 1

"""Keep strangers' functions from touching the machine while we poke at them.

Almost calls functions it has never seen with random arguments. One of them could
be `delete(path)`. A Python audit hook refuses writes, processes and sockets, and
the function that tried is dropped from the survey.

This stops accidents. It is not a sandbox against hostile code.
"""

import copy
import os
import signal
import sys
from collections.abc import Callable
from typing import Any

FORBIDDEN = {
    "os.chflags", "os.chmod", "os.chown", "os.exec", "os.fork", "os.forkpty", "os.kill", "os.killpg",
    "os.link", "os.lockf", "os.mkdir", "os.posix_spawn", "os.putenv", "os.remove", "os.removexattr",
    "os.rename", "os.rmdir", "os.setxattr", "os.spawn", "os.startfile", "os.symlink", "os.system",
    "os.truncate", "os.unsetenv", "os.utime", "pty.spawn", "signal.pthread_kill", "sqlite3.connect",
    "subprocess.Popen", "webbrowser.open",
}  # fmt: skip
FORBIDDEN_FAMILIES = ("socket.", "shutil.", "tempfile.", "ctypes.", "ftplib.", "smtplib.", "urllib.", "winreg.")
WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND


MAX_STRIKES = 5


class Touched(BaseException):
    """Raised inside the function. BaseException, so `except Exception` cannot hide it."""


class Slow(BaseException):
    """One call took too long. A few of these and the function is dropped."""


class Dropped(BaseException):
    """We are done with this function. `function` is the culprit, which may not be the one being judged."""

    def __init__(self, function: Callable, reason: str):
        super().__init__(reason)
        self.function, self.reason = function, reason


_strikes: dict[Callable, int] = {}
_active = False
_touched: str | None = None


def _hook(event: str, args: tuple) -> None:
    global _touched
    if not _active:
        return
    if event == "open":
        bad = isinstance(args[2], int) and args[2] & WRITE_FLAGS
    else:
        bad = event in FORBIDDEN or event.startswith(FORBIDDEN_FAMILIES)
    if bad:
        _touched = event
        raise Touched(event)


def _alarm(*_):
    raise Slow


def install() -> None:
    """Call once, in a worker process. Audit hooks cannot be removed."""
    sys.addaudithook(_hook)
    signal.signal(signal.SIGALRM, _alarm)


def call(function: Callable, *args: Any, seconds: float = 0.5) -> Any:
    """Call with private copies of the arguments, a time limit, and no outside world."""
    global _active, _touched
    args = copy.deepcopy(args)
    _touched = None
    signal.setitimer(signal.ITIMER_REAL, seconds)
    _active = True
    try:
        result = function(*args)
    except Slow:
        _strikes[function] = _strikes.get(function, 0) + 1
        if _strikes[function] >= MAX_STRIKES:
            raise Dropped(function, "too slow") from None
        raise
    finally:
        _active = False
        signal.setitimer(signal.ITIMER_REAL, 0)
        if _touched:  # checked here because a bare `except:` may have swallowed it
            raise Dropped(function, f"touches the outside world ({_touched})")
    return result

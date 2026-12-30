"""Keep strangers' functions from touching the machine while we poke at them.

Almost calls functions it has never seen with random arguments. One of them could
be `delete(path)`. A Python audit hook refuses writes, processes and sockets, and
the function that tried is dropped from the survey.

Importing gets a gentler rule. Loading a C library or setting an environment variable
is normal there, and a refusal looks like a read-only machine, which many packages
already cope with.

This stops accidents. It is not a sandbox against hostile code.
"""

import _thread
import contextlib
import copy
import importlib
import inspect
import io
import itertools
import os
import resource
import signal
import sys
import threading
from collections.abc import Callable, Iterator
from datetime import date
from typing import Any

from almost_laws.answers import Items
from almost_laws.values import With

FORBIDDEN = {
    "os.chdir", "os.chflags", "os.chmod", "os.chown", "os.exec", "os.fork", "os.forkpty", "os.kill", "os.killpg",
    "os.link", "os.lockf", "os.mkdir", "os.mkfifo", "os.mknod", "os.posix_spawn", "os.putenv", "os.remove", "os.removexattr",
    "os.rename", "os.rmdir", "os.setxattr", "os.spawn", "os.startfile", "os.symlink", "os.system",
    "os.truncate", "os.unsetenv", "os.utime", "pty.spawn", "signal.pthread_kill", "sqlite3.connect",
    "subprocess.Popen", "_posixsubprocess.fork_exec", "webbrowser.open",
}  # fmt: skip
FORBIDDEN_FAMILIES = ("socket.", "shutil.", "tempfile.", "ctypes.", "ftplib.", "smtplib.", "urllib.", "winreg.")
FINE_WHEN_IMPORTING = ("ctypes.", "os.putenv", "os.unsetenv", "socket.__new__", "socket.gethostname")
WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND

SECONDS = 0.5
MEMORY = 2 << 30  # bytes. Linux only: macOS does not enforce it
FILE_SIZE = 10 << 20  # bytes. Mostly for a function that never stops printing errors
UNAUDITED = (("os", "mkfifo"), ("os", "mknod"), ("_posixsubprocess", "fork_exec"))  # Python has no audit event for these
MAX_STRIKES = 5
FIRST_ITEMS = 50  # of an iterator, which may never end
UNCHANGEABLE = {bool, int, float, str, bytes, date, type(None)}  # exactly these: a subclass may hold anything
UNSTEADY = "gives a different answer each time"


class Touched(BaseException):
    """Raised inside the function. BaseException, so `except Exception` cannot hide it."""


class Slow(BaseException):
    """One call took too long. A few of these and the function is dropped."""


class Dropped(BaseException):
    """We are done with this function. `function` is the culprit, which may not be the one being judged."""

    def __init__(self, function: Callable, reason: str, haunted: bool = False):
        super().__init__(reason)
        self.function, self.reason = function, reason
        self.haunted = haunted  # something of it still runs, so this process should not be used again


_strikes: dict[Callable, int] = {}
_doing: str | None = None  # "importing", "calling", or None when only our own code runs
_touched: str | None = None
_thread_here = threading.local()
trace: list[tuple[Callable, tuple, Any]] | None = None  # when a list, `call` notes what it asked and what came back


def was_slow(function: Callable) -> bool:
    return function in _strikes


def _hook(event: str, args: tuple) -> None:
    global _touched
    ours = _thread.get_ident() == threading.main_thread().ident or getattr(_thread_here, "trusted", False)
    if ours and not _doing:
        return  # but a thread we do not know may outlive the call that started it
    if event == "open":
        # `open(4)` takes over a file that is already open, and closes it. That may be our own line to the parent.
        borrowed = isinstance(args[0], int) and _doing == "calling"
        bad = borrowed or (isinstance(args[2], int) and args[2] & WRITE_FLAGS and args[0] != os.devnull)
    else:
        bad = event in FORBIDDEN or event.startswith(FORBIDDEN_FAMILIES)
    if not bad or (_doing != "calling" and event.startswith(FINE_WHEN_IMPORTING)):
        return
    if _doing:
        _touched = event
    raise Touched(event) if ours and _doing == "calling" else PermissionError(f"Almost refused {event}")


def trust_this_thread() -> None:
    """For threads that run only our own code, in case the guard is installed in the process that compares."""
    _thread_here.trusted = True


def _audited(name: str, original: Callable) -> Callable:
    def audited(*args, **kwargs):
        _hook(name, args)
        return original(*args, **kwargs)

    return audited


@contextlib.contextmanager
def importing() -> Iterator[None]:
    global _doing
    _doing = "importing"
    try:
        yield
    finally:
        _doing = None


def forget() -> None:
    global _touched
    _touched = None


def refusal() -> str | None:
    """Why the last import was refused, if it was."""
    return _touched and f"touches the outside world when imported ({_touched})"


def _alarm(*_):
    raise Slow


def install() -> None:
    """Call once, in a worker process. Audit hooks cannot be removed."""
    sys.addaudithook(_hook)
    for module, name in UNAUDITED:
        loaded = importlib.import_module(module)
        if hasattr(loaded, name):
            setattr(loaded, name, _audited(f"{module}.{name}", getattr(loaded, name)))
    for limit, size in ((resource.RLIMIT_DATA, MEMORY), (resource.RLIMIT_FSIZE, FILE_SIZE)):
        with contextlib.suppress(OSError, ValueError):
            resource.setrlimit(limit, (size, resource.getrlimit(limit)[1]))
    signal.signal(signal.SIGALRM, _alarm)


def _copy(args: tuple) -> tuple:
    """`copy.deepcopy`, with a short way for the simple values that make up nearly every call."""
    if all(type(arg) in UNCHANGEABLE for arg in args):
        return args
    if any(type(arg) is Items for arg in args):  # it was an iterator, so hand over an iterator
        return tuple(iter(copy.deepcopy(list(arg))) if type(arg) is Items else copy.deepcopy(arg) for arg in args)
    if len(args) == 1:  # two arguments may be the same list, and must stay so
        [arg] = args
        if type(arg) is list and all(type(item) in UNCHANGEABLE for item in arg):
            return (arg[:],)
        if type(arg) is dict and all(type(key) in UNCHANGEABLE and type(arg[key]) in UNCHANGEABLE for key in arg):
            return (arg.copy(),)
    return copy.deepcopy(args)


def ask(function: Callable, *args: Any) -> Any:
    """Call with private copies of the arguments, a time limit, and no outside world. Iterators come back as `Items`."""
    return _call(function, _copy(args))


def call(function: Callable, *args: Any) -> Any:
    """`ask`, for laws. An iterator that raises halfway counts as raising."""
    try:
        result = ask(function, *args)
        if type(result) is Items and result.error:
            raise result.error
    except (Exception, Slow) as error:
        if trace is not None:
            trace.append((function, args, error))
        raise
    if trace is not None:
        trace.append((function, args, result))
    return result


def _lazy(value: Any) -> bool:
    kind = type(value)
    return hasattr(kind, "__next__") and hasattr(kind, "__iter__") and not isinstance(value, io.IOBase)


def _read(value: Any, depth: int = 4) -> Any:
    """Replace iterators by their first items, also inside lists and tuples. Anything else comes back as it is."""
    if _lazy(value):
        items = Items()
        try:
            for item in itertools.islice(value, FIRST_ITEMS):
                items.append(_read(item, depth - 1) if depth else item)
        except MemoryError:
            raise
        except Exception as error:
            if not items:
                raise  # whoever reads it cannot tell this from a function that raises
            items.error = error
        items.cut = len(items) == FIRST_ITEMS
        if inspect.isgenerator(value):
            value.close()  # now, while the guard is watching
        return items
    if depth and type(value) in (list, tuple):
        read = [_read(item, depth - 1) for item in value[:FIRST_ITEMS]]
        if any(new is not old for new, old in zip(read, value, strict=False)):
            return type(value)([*read, *value[FIRST_ITEMS:]])
    return value


def _call(function: Callable, args: tuple) -> Any:
    global _doing, _touched
    _touched = None
    threads = _thread._count()
    signal.setitimer(signal.ITIMER_REAL, SECONDS)
    _doing = "calling"
    try:
        if args and type(args[-1]) is With:
            named = {arg.name: arg.value for arg in args if type(arg) is With}
            result = function(*(arg for arg in args if type(arg) is not With), **named)
        else:
            result = function(*args)
        result = _read(result)
    except Slow:
        _strikes[function] = _strikes.get(function, 0) + 1
        if _strikes[function] >= MAX_STRIKES:
            raise Dropped(function, "too slow") from None
        raise
    except MemoryError:
        raise Dropped(function, "runs out of memory") from None
    except SystemExit:
        raise Dropped(function, "exits the program") from None
    finally:
        _doing = None
        signal.setitimer(signal.ITIMER_REAL, 0)
        if _touched:  # checked here because a bare `except:` may have swallowed it
            raise Dropped(function, f"touches the outside world ({_touched})", haunted=_thread._count() > threads)
    if _thread._count() > threads:
        raise Dropped(function, "leaves a thread running", haunted=True)
    return result

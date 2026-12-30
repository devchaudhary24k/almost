"""Find a module's functions, and work out what to feed each one.

When a function cannot be judged there is always a reason, and `audition` gives it.
Silence would look like "nothing to report", which is a different thing.
"""

import ast
import builtins
import collections.abc
import dis
import functools
import inspect
import itertools
import sys
import time
import types
import typing
from collections.abc import Callable, Iterator

from almost_laws import guard
from almost_laws.answers import alike, reveal
from almost_laws.values import KINDS, LONGEST, With, cases, merge, same

FUNCTION_TYPES = (types.FunctionType, types.BuiltinFunctionType, functools._lru_cache_wrapper)
SAMPLE = 48  # inputs to try on each candidate signature...
ENOUGH = 12  # ...stopping early after this many answers, unless they are all the same
FEWEST = 6  # fewer answers than this, and the function does not really take these kinds
MAX_MIXED = 3
MAX_OPTIONS = 6
MAX_CONSTANTS = 100
MAX_FROM_TABLE = 20
PATIENCE = 4  # seconds to find out what one function takes
# Without hints we only see what a function puts up with. One kind per family is plenty: the rest repeat its laws.
FAMILY = {"bytes": "str", "list[float]": "list[int]", "list[str]": "list[int]", "dict[int, int]": "dict[str, int]"}
# Kinds a function rarely takes without saying so.
SHY = ("bool", "datetime", "timedelta", "Decimal", "tuple[int, ...]", "tuple[str, ...]")
UNHINTED = [name for name in KINDS if name not in SHY]
ABSTRACT = {
    collections.abc.Iterable: list,
    collections.abc.Collection: list,
    collections.abc.Sequence: list,
    collections.abc.MutableSequence: list,
    collections.abc.Mapping: dict,
    collections.abc.MutableMapping: dict,
}


def public(module: types.ModuleType) -> Iterator[tuple[str, Callable]]:
    """The functions a module offers, by name: those of its own package, and any it lists in `__all__`."""
    package = module.__name__.partition(".")[0].removeprefix("_")
    promised = getattr(module, "__all__", ())
    for name, value in sorted(vars(module).items()):
        if name.startswith("_") or not isinstance(value, FUNCTION_TYPES):
            continue
        if isinstance(value, types.BuiltinFunctionType) and not isinstance(value.__self__, types.ModuleType):
            continue  # a method of some hidden object, like `random.random`
        # `bisect.bisect` says it comes from `_bisect`, and `posixpath.normpath` from `posix`.
        if (value.__module__ or "").partition(".")[0].removeprefix("_") == package or name in promised:
            yield name, value


def _hinted(annotation) -> list[str]:
    """Kinds an annotation allows. Empty: it wants something we cannot make."""
    if annotation in (inspect.Parameter.empty, typing.Any, object):
        return UNHINTED
    if isinstance(annotation, typing.TypeVar):
        options = annotation.__constraints__ or (annotation.__bound__ or object,)
        return [name for name in KINDS if any(name in _hinted(o) for o in options)]
    if isinstance(annotation, typing.NewType):
        return _hinted(annotation.__supertype__)
    if hasattr(annotation, "__value__"):  # type Name = ...
        return _hinted(annotation.__value__)
    origin, inner = typing.get_origin(annotation), typing.get_args(annotation)
    if origin in (typing.Union, types.UnionType):
        return [name for name in KINDS if any(name in _hinted(o) for o in inner)]
    if origin is typing.Annotated:
        return _hinted(inner[0])
    container = ABSTRACT.get(origin or annotation, origin or annotation)
    names = [name for name, kind in KINDS.items() if kind.type is container]
    if not inner or container not in (list, dict, tuple):
        return names
    if container is tuple and inner[1:] != (...,):
        return []
    items = [_hinted(o) for o in inner if o is not ...]
    return [n for n in names if all(i in allowed for i, allowed in zip(KINDS[n].items, items, strict=False))]


class _Anything(type):
    """Stands in for a name we cannot find, so that the rest of a hint like `ndarray | float` still means something."""

    def __getattr__(cls, name: str) -> type:
        if name.startswith("__"):
            raise AttributeError(name)
        return _Anything(name, (), {})

    def __getitem__(cls, _) -> type:
        return cls


class _Names(dict):
    def __missing__(self, name: str) -> type:
        return _Anything(name, (), {})


@functools.cache
def _names(module: str) -> _Names:
    """Everything a hint in this module may mention, including what it imports or defines only `if TYPE_CHECKING`."""
    loaded = sys.modules.get(module)
    names = _Names({**vars(builtins), **vars(typing), **vars(collections.abc)})
    try:
        tree = ast.parse(inspect.getsource(loaded))
    except (OSError, TypeError, SyntaxError):
        tree = ast.Module([], [])
    names.update(vars(loaded) if loaded else {})
    for block in tree.body:
        if not isinstance(block, ast.If) or "TYPE_CHECKING" not in ast.unparse(block.test):
            continue
        for line in block.body:
            if isinstance(line, ast.ImportFrom) and line.level:
                continue
            roots = [n.name for n in line.names] if isinstance(line, ast.Import) else [getattr(line, "module", None) or "sys"]
            if all(r.partition(".")[0] in sys.stdlib_module_names for r in roots):
                try:
                    exec(compile(ast.Module([line], []), module, "exec"), {}, names)
                except Exception:
                    continue
    return names


def _annotation(function, parameter: inspect.Parameter):
    """Resolve one hint. If that fails it comes back as it was written."""
    hint = parameter.annotation
    try:
        for _ in range(3):  # an alias may be written as text too
            if not isinstance(hint, str):
                break
            hint = eval(hint, {}, _names(inspect.unwrap(function).__module__))
    except Exception:
        return parameter.annotation
    return hint


def _simple(item, function: Callable) -> int | float | str | None:
    """A constant worth trying, or None."""
    if isinstance(item, (str, bytes)) and len(item) <= LONGEST and item != function.__doc__:
        return item if isinstance(item, str) else item.decode(errors="replace")
    return item if type(item) in (int, float) and abs(item) < 1e40 else None


def _flat(table) -> Iterator:
    """The simple values in a table, wherever they are."""
    if isinstance(table, dict):
        table = [*table.keys(), *table.values()]
    if isinstance(table, (list, tuple, set, frozenset)):
        for item in sorted(table, key=repr) if isinstance(table, (set, frozenset)) else table:
            yield from _flat(item)
    else:
        yield table


@functools.cache  # asked again for every kind of input
def constants(function: Callable) -> tuple:
    """Numbers and strings a function uses, because that is where its behaviour is likely to turn.

    Its own come first, then those of the tables and private helpers it names, until there are enough.
    """
    package = (function.__module__ or "").partition(".")[0]
    found: dict = {}
    waiting: list = [inspect.unwrap(function)]
    seen: set[int] = set()
    while waiting and len(found) < MAX_CONSTANTS:
        helper = waiting.pop(0)
        codes, tables = [getattr(helper, "__code__", None)], []
        if id(helper) in seen:
            continue
        seen.add(id(helper))
        while codes:
            code = codes.pop()
            if not isinstance(code, types.CodeType):
                continue
            codes += code.co_consts
            # Python 3.14 keeps small numbers in the instructions instead
            small = [i.argval for i in dis.get_instructions(code) if i.opname == "LOAD_SMALL_INT"]
            for item in [*_flat(code.co_consts), *small]:
                if _simple(item, helper) is not None:
                    found[type(item), item] = _simple(item, helper)
            for name in code.co_names:
                value = helper.__globals__.get(name)
                if isinstance(value, types.FunctionType) and value.__module__.partition(".")[0] == package:
                    waiting.append(inspect.unwrap(value))
                elif isinstance(value, (str, int, float, dict, list, tuple, set, frozenset)) and not name.startswith("__"):
                    tables.append(value)
        for table in tables:
            simple = [v for v in itertools.islice(_flat(table), 5000) if _simple(v, helper) is not None]
            for item in simple[:: len(simple) // MAX_FROM_TABLE + 1]:
                found.setdefault((type(item), item), _simple(item, helper))
    return merge(itertools.islice(found.values(), MAX_CONSTANTS))


def parameters(function: Callable) -> dict[str, inspect.Parameter]:
    try:
        return dict(inspect.signature(function).parameters)
    except (TypeError, ValueError):
        return {}


def options(function: Callable, kinds: tuple[str, ...], beat: Callable, examples: tuple = ()) -> list[str]:
    """Optional arguments we know how to change, as `name=kind`, that a function which takes `kinds` copes with."""
    found = []
    for p in parameters(function).values():
        if p.default is p.empty or p.kind not in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY) or len(found) == MAX_OPTIONS:
            continue
        plain = [name for name, kind in KINDS.items() if kind.type is type(p.default) and not kind.items]
        hinted = [] if p.annotation is p.empty else _hinted(_annotation(function, p))
        if not plain and hinted in ([], UNHINTED):
            continue
        beat()
        option = f"{p.name}={(plain or hinted)[0]}"
        if _try(function, (*kinds, option), examples)[1] in (None, CONSTANT):
            found.append(option)
    return found


def audition(
    function: Callable, beat: Callable, examples: tuple = (), flat: list | None = None
) -> tuple[list[tuple[str, ...]], str | None]:
    """Return what to feed a function, or an empty list and the reason. `flat` collects what always got one answer."""
    try:
        parameters = list(inspect.signature(function).parameters.values())
    except (TypeError, ValueError):
        return [], "its signature cannot be read"
    for p in parameters:
        if p.kind is p.KEYWORD_ONLY and p.default is p.empty:
            return [], f"needs the keyword argument {p.name}"
    needed = [p for p in parameters if p.default is p.empty and p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]
    if len(needed) > 3:
        return [], f"needs {len(needed)} arguments"
    choices, guessing = [], False
    for p in needed:
        choices.append(_hinted(_annotation(function, p)))
        guessing = guessing or choices[-1] == UNHINTED
        if not choices[-1]:
            hint = p.annotation
            return [], f"{p.name} wants {hint if isinstance(hint, str) else inspect.formatannotation(hint)}"

    if needed:
        accepted, reason = _accepted(function, choices, guessing, beat, examples, flat)
    else:
        _, failure = _try(function, (), examples)
        accepted, reason = ([()], None) if failure == CONSTANT else ([], failure[1])
    return accepted, reason


def _accepted(
    function: Callable, choices: list[list[str]], guessing: bool, beat: Callable, examples: tuple, flat: list | None
) -> tuple[list, str | None]:
    """Which combinations of kinds the function takes, best first."""
    alike, mixed, failures = [], [], set()
    started = time.monotonic()
    for kinds in itertools.product(*choices):
        if time.monotonic() - started > PATIENCE:  # with two arguments there are over a hundred combinations
            failures.add((1, "too slow to find out what it takes"))
            break
        beat()
        rate, failure = _try(function, kinds, examples)
        if failure:
            failures.add(failure)
            if failure == CONSTANT and flat is not None:
                flat.append(kinds)
        else:
            (alike if len(set(kinds)) == 1 else mixed).append((-rate, len(alike) + len(mixed), kinds))
    alike.sort()
    if guessing:
        best: dict = {}
        for entry in alike:
            best.setdefault(FAMILY.get(entry[-1][0], entry[-1][0]), entry)
        alike = list(best.values())
    accepted = alike + sorted(mixed)[:MAX_MIXED]
    return [kinds for *_, kinds in accepted], None if accepted else max(failures)[1]


REFUSALS = (TypeError, AttributeError, NotImplementedError)  # says "wrong kind of thing", not "bad value"
REJECTS = (0, "rejects nearly everything we feed it")
UNSTEADY = (1, "its answers change from call to call")
CONSTANT = (2, "gives the same answer to everything")


def _equal(a, b) -> bool:
    if same(a, b):
        return True
    a, b = reveal(a), reveal(b)
    return None not in (a, b) and alike(a, b)


def _try(function: Callable, kinds: tuple[str, ...], examples: tuple) -> tuple[float, tuple[int, str] | None]:
    """Return how often the function accepts these kinds, and what is wrong with them if anything is.

    A function that returns nothing may still say something, by raising or not.
    """

    def answer(*args, **options):
        result = function(*args, **options)
        return result, args

    started = time.monotonic()
    tried, declined, answers, varies = 0, 0, [], False
    # Examples come from anywhere near the name, so many are no use, and two good ones at once are rare.
    sample = 4 * SAMPLE if examples else SAMPLE
    for args in cases(kinds, sample, seed=0, constants=constants(function), examples=examples):
        if time.monotonic() - started > PATIENCE:
            break
        tried += 1
        try:
            result, after = guard.call(answer, *args)
            again, _ = guard.call(answer, *args)
            if not _equal(result, again):
                unclear = reveal(result) is None
                return 0, (1, f"returns {type(result).__name__}, which we cannot compare") if unclear else UNSTEADY
            needed = tuple(arg for arg in args if not isinstance(arg, With))
            varies = varies or not same(after, needed) or bool(answers and not _equal(answers[0], result))
        except (Exception, guard.Slow) as error:
            declined += not isinstance(error, (guard.Slow, *REFUSALS))
            if tried == sample // 4 and not answers and not declined:
                break
            continue
        answers.append(result)
        if len(answers) >= ENOUGH and varies:
            break
    judges = answers and declined and (answers[0] is None or answers[0] is True) and len(answers) + declined > tried / 2
    if len(answers) < min(FEWEST, tried) and not judges:
        return 0, REJECTS
    if not varies and not judges:
        return 0, CONSTANT
    return len(answers) / tried, None

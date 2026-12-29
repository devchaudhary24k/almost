"""Find a module's functions, and work out what to feed each one.

When a function cannot be judged there is always a reason, and `audition` gives it.
Silence would look like "nothing to report", which is a different thing.
"""

import collections.abc
import dis
import functools
import inspect
import itertools
import types
import typing
from collections.abc import Callable, Iterator

from almost_laws import guard
from almost_laws.values import KINDS, LONGEST, cases, merge, same

FUNCTION_TYPES = (types.FunctionType, types.BuiltinFunctionType, functools._lru_cache_wrapper)
SAMPLE = 48  # inputs to try on each candidate signature...
ENOUGH = 12  # ...stopping early after this many answers, unless they are all the same
FEWEST = 6  # fewer answers than this, and the function does not really take these kinds
MAX_MIXED = 3
# Without hints we only see what a function puts up with. One kind per family is plenty: the rest repeat its laws.
FAMILY = {"bytes": "str", "list[float]": "list[int]", "list[str]": "list[int]", "dict[int, int]": "dict[str, int]"}
UNHINTED = [name for name in KINDS if name != "bool"]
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
    origin, inner = typing.get_origin(annotation), typing.get_args(annotation)
    if origin in (typing.Union, types.UnionType):
        return [name for name in KINDS if any(name in _hinted(o) for o in inner)]
    container = ABSTRACT.get(origin or annotation, origin or annotation)
    names = [name for name, kind in KINDS.items() if kind.type is container]
    if not inner or container not in (list, dict):
        return names
    items = [_hinted(o) for o in inner]
    return [n for n in names if all(i in allowed for i, allowed in zip(KINDS[n].items, items, strict=False))]


def _annotation(function, parameter: inspect.Parameter):
    """Resolve one hint. Names that exist only for type checkers come back as they were written."""
    hint = parameter.annotation
    if not isinstance(hint, str):
        return hint
    names = {**vars(typing), **vars(collections.abc), **getattr(inspect.unwrap(function), "__globals__", {})}
    try:
        return eval(hint, names)
    except Exception:
        return hint


def constants(function: Callable) -> tuple:
    """Numbers and strings written in a function's own code, which is where its behaviour is likely to turn."""
    found: list = []
    waiting = [getattr(inspect.unwrap(function), "__code__", None)]
    while waiting:
        item = waiting.pop()
        if isinstance(item, types.CodeType):
            waiting += item.co_consts
            # Python 3.14 keeps small numbers in the instructions instead
            waiting += [i.argval for i in dis.get_instructions(item) if i.opname == "LOAD_SMALL_INT"]
        elif isinstance(item, (tuple, frozenset)):
            waiting += item
        elif isinstance(item, (str, bytes)) and len(item) <= LONGEST and item != function.__doc__:
            found.append(item if isinstance(item, str) else item.decode(errors="replace"))
        elif type(item) in (int, float) and abs(item) < 1e18:
            found.append(item)
    return merge(found)


def audition(function: Callable, beat: Callable, examples: tuple = ()) -> tuple[list[tuple[str, ...]], str | None]:
    """Return what to feed a function, or an empty list and the reason."""
    try:
        parameters = inspect.signature(function).parameters.values()
    except (TypeError, ValueError):
        return [], "its signature cannot be read"
    for p in parameters:
        if p.kind is p.KEYWORD_ONLY and p.default is p.empty:
            return [], f"needs the keyword argument {p.name}"
    needed = [p for p in parameters if p.default is p.empty and p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]
    if len(needed) not in (1, 2):
        return [], f"needs {len(needed)} arguments" if needed else "has no required arguments"
    options, guessing = [], False
    for p in needed:
        hint = _annotation(function, p)
        options.append(_hinted(hint))
        guessing = guessing or options[-1] == UNHINTED
        if not options[-1]:
            return [], f"{p.name} wants {hint if isinstance(hint, str) else inspect.formatannotation(hint)}"

    alike, mixed, failures = [], [], set()
    for kinds in itertools.product(*options):
        beat()
        rate, failure = _try(function, kinds, examples)
        if failure:
            failures.add(failure)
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


REJECTS = (0, "rejects nearly everything we feed it")
UNSTEADY = (1, "its answers cannot be compared, or change from call to call")
CONSTANT = (2, "gives the same answer to everything")


def _try(function: Callable, kinds: tuple[str, ...], examples: tuple) -> tuple[float, tuple[int, str] | None]:
    """Return how often the function accepts these kinds, and what is wrong with them if anything is."""

    def answer(*args):
        result = function(*args)
        return result, args

    tried, answers, varies = 0, [], False
    # Examples come from anywhere near the name, so many are no use, and two good ones at once are rare.
    sample = 4 * SAMPLE if examples else SAMPLE
    for args in cases(kinds, sample, seed=0, constants=constants(function), examples=examples):
        tried += 1
        try:
            result, after = guard.call(answer, *args)
            again, _ = guard.call(answer, *args)
            if not same(result, again):
                return 0, UNSTEADY
            varies = varies or not same(after, args) or bool(answers and not same(answers[0], result))
        except (Exception, guard.Slow):
            if tried == sample // 4 and not answers:
                break
            continue
        answers.append(result)
        if len(answers) >= ENOUGH and varies:
            break
    if len(answers) < min(FEWEST, tried):
        return 0, REJECTS
    if not varies:
        return 0, CONSTANT
    return len(answers) / tried, None

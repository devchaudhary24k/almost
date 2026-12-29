"""Look inside classes, by turning "build one, then call a method" into a plain function.

`Version.bump(self, by)` becomes a function of the constructor's arguments and `by`. Everything
that can feed and compare functions then works on it unchanged.
"""

import enum
import functools
import inspect
import typing
from collections.abc import Callable, Iterator

MOST = 2  # arguments, for the constructor and the method together
UNARY = {"__str__": "str({})", "__repr__": "repr({})", "__len__": "len({})", "__bool__": "bool({})", "__iter__": "list({})"}
SELF = getattr(typing, "Self", "Self")  # Python 3.10 has none
BINARY = {"__eq__": "{} == {}", "__lt__": "{} < {}", "__add__": "{} + {}", "__sub__": "{} - {}"}
DO = {"str": str, "repr": repr, "len": len, "bool": bool, "list": list}
OPERATE = {
    "__eq__": lambda a, b: a == b,
    "__lt__": lambda a, b: a < b,
    "__add__": lambda a, b: a + b,
    "__sub__": lambda a, b: a - b,
}


def _needed(function: Callable, skip: int = 0) -> list[inspect.Parameter] | None:
    """The arguments that must be given. None: we cannot call this."""
    try:
        parameters = list(inspect.signature(function).parameters.values())[skip:]
    except (TypeError, ValueError):
        return None
    needed = [p for p in parameters if p.default is p.empty and p.kind not in (p.VAR_POSITIONAL, p.VAR_KEYWORD)]
    return None if any(p.kind is p.KEYWORD_ONLY for p in needed) else needed


def _to_build(cls: type, least: int = 1) -> list[inspect.Parameter] | None:
    """What to give the constructor. If it needs nothing, its first argument, or every object would be an empty one."""
    needed = _needed(cls)
    if needed is None or len(needed) >= least:
        return needed
    given = [p for p in inspect.signature(cls).parameters.values() if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]
    return [p.replace(default=p.empty) for p in given[:least]]


def methods(cls: type, ours: Callable[[Callable], bool]) -> Iterator[tuple[str, Callable, str]]:
    """Yield (name, function, how to write a call), for each method that `ours` accepts as the package's own."""
    if issubclass(cls, (BaseException, enum.Enum)):
        return
    build = None if inspect.isabstract(cls) or getattr(cls, "_is_protocol", False) else _to_build(cls)
    made = f"{cls.__name__}({', '.join('{}' for _ in build or ())})"
    if build and inspect.isfunction(cls.__init__) and ours(cls.__init__):
        # Which arguments does it refuse? With every argument we can give, since the methods get only what is needed.
        everything = _to_build(cls, MOST)
        yield from _function(cls, "__init__", cls.__init__, cls, everything, cls.__name__)
    for name in dir(cls):
        found = inspect.getattr_static(cls, name)
        if isinstance(found, (staticmethod, classmethod)):
            if not name.startswith("_") and ours(found.__func__):
                bound = getattr(cls, name)
                yield from _function(cls, name, found.__func__, bound, _needed(bound), f"{cls.__name__}.{name}")
            continue
        if build is None:
            continue
        if isinstance(found, (property, functools.cached_property)):
            behind = found.fget if isinstance(found, property) else found.func
            if not name.startswith("_") and behind and ours(behind):
                yield from _function(cls, name, behind, lambda *a, _n=name: getattr(cls(*a), _n), build, made, called=False)
        elif not inspect.isfunction(found) or not ours(found):
            continue
        elif name in UNARY:
            shown = UNARY[name]
            action = DO[shown.partition("(")[0]]
            yield from _function(cls, name, found, lambda *a, _do=action: _do(cls(*a)), build, shown.format(made), called=False)
        elif name in BINARY and len(build) == 1:
            twice = [build[0].replace(name=n) for n in ("one", "other")]
            operate = OPERATE[name]
            shown = BINARY[name].format(made, made)
            yield from _function(cls, name, found, lambda a, b, _do=operate: _do(cls(a), cls(b)), twice, shown, called=False)
        elif not name.startswith("_"):
            more = _needed(found, skip=1)
            if more is None:
                continue
            # A method that wants another object of its own class gets one.
            own = {i for i, p in enumerate(more) if len(build) == 1 and p.annotation in (cls, cls.__name__, "Self", SELF)}
            asked = build + [build[0].replace(name=p.name) if i in own else p for i, p in enumerate(more)]
            shown = f"{made}.{name}({', '.join(made if i in own else '{}' for i in range(len(more)))})"
            yield from _function(cls, name, found, _use(cls, name, len(build), own), asked, shown, called=False)


def _use(cls: type, name: str, split: int, own: set[int]) -> Callable:
    def use(*args):
        thing = cls(*args[:split])
        result = getattr(thing, name)(*(cls(a) if i in own else a for i, a in enumerate(args[split:])))
        return thing if result is None else result  # it probably changed the object

    return use


def _function(cls, name, behind, action, needed, shown, called=True) -> Iterator[tuple[str, Callable, str]]:
    if not needed or len(needed) > MOST:
        return

    def function(*args):
        return action(*args)

    # `__wrapped__` leads to the method's own source, constants and globals.
    functools.update_wrapper(function, behind)
    names = [f"{p.name}_{i}" for i, p in enumerate(needed)]  # the constructor and the method may use the same name
    function.__signature__ = inspect.Signature(
        [p.replace(name=n, kind=p.POSITIONAL_ONLY) for n, p in zip(names, needed, strict=True)]
    )
    if called:
        shown += f"({', '.join('{}' for _ in needed)})"
    yield f"{cls.__name__}.{name}", function, shown

"""Put a package's global state back after a function changed it, so that one function cannot spoil another's answers.

`yaml.add_constructor` with random arguments changes what `yaml.safe_load` returns from then on. A package's modules, classes
and shared objects are remembered
once, as what each container held.
"""

import sys
import types
from collections import deque
from operator import is_
from typing import Any

MOST = 50_000  # containers to remember. shortcut: anything beyond that is not restored; raise it if a package needs it


class Memory:
    def __init__(self, package: str):
        self.package = package
        self.kept: list[tuple[Any, Any]] = []  # a container, and what it held
        seen: set[int] = set()
        waiting: deque = deque(m for name, m in sorted(sys.modules.items()) if self._ours(name) and m)
        while waiting and len(self.kept) < MOST:
            thing = waiting.popleft()
            if id(thing) in seen:
                continue
            seen.add(id(thing))
            holds = self._inside(thing)
            if holds is not None:
                self.kept.append((thing, holds))
                waiting.extend(holds.values() if isinstance(holds, dict) else holds if isinstance(holds, list) else ())

    def _ours(self, module: Any) -> bool:
        return isinstance(module, str) and module.partition(".")[0] == self.package

    def _inside(self, thing: Any) -> dict | list | set | None:
        """A shallow copy of what `thing` holds, if it is something that can change and belongs to the package."""
        if type(thing) in (dict, list, set):
            return thing.copy()
        if isinstance(thing, types.ModuleType):
            return dict(vars(thing)) if self._ours(thing.__name__) else None
        owner = thing if isinstance(thing, type) else type(thing)
        holds = getattr(thing, "__dict__", None) if self._ours(getattr(owner, "__module__", None)) else None
        return dict(holds) if isinstance(holds, (dict, types.MappingProxyType)) else None

    def restore(self) -> bool:
        """Undo every change. Returns whether there was one."""
        changed = False
        for thing, held in self.kept:
            now = thing if type(thing) in (dict, list, set) else vars(thing)
            if len(now) == len(held) and (now == held if type(held) is set else _identical(now, held)):
                continue
            if type(thing) is list:
                thing[:] = held
            elif type(thing) in (dict, set):
                thing.clear()
                thing.update(held)
            elif not self._put_back(thing, dict(now), held):
                continue
            changed = True
        return changed

    def _put_back(self, thing: Any, now: dict, held: dict) -> bool:
        changed = False
        for name in now.keys() | held.keys():
            if name in held and now.get(name) is held[name]:
                continue
            if isinstance(now.get(name), types.ModuleType) or (name.startswith("__") and name.endswith("__")):
                continue  # importing a submodule is not a change of heart, and Python keeps its own notes in a class
            try:
                if name in held:
                    setattr(thing, name, held[name])
                else:
                    delattr(thing, name)
                changed = True
            except (AttributeError, TypeError):
                pass  # it does not want to be changed from outside
        return changed


def _identical(now: Any, held: Any) -> bool:
    if isinstance(held, dict):
        return all(map(is_, now.keys(), held.keys())) and all(map(is_, now.values(), held.values()))
    return all(map(is_, now, held))

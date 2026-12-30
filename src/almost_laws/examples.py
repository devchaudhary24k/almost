"""Realistic inputs, from the tests and docstrings a project already has.

Random text is almost never a version number, a URL or a date. The project's own tests are full of
them. Only the old version's tests are read: a new test that comes with a change would hand us the
input it was written for, and then finding the change would prove nothing.
"""

import ast
import doctest
import re
import warnings
from collections import defaultdict
from collections.abc import Iterable, Iterator
from pathlib import Path

TEST = re.compile(r"(^|/)(tests?|testing)/|(^|/)(test_[^/]*|[^/]*_test|tests?)\.py$")
LONGEST = 200
MOST_FILES = 3000
MOST = 300  # for each name
PLENTY = 10


def gather(places: Iterable[str | Path]) -> dict[str, list]:
    """Return {name: values found near it}, for every name that tests or docstring examples use."""
    near: dict[str, dict] = defaultdict(dict)
    given: dict[str, dict] = defaultdict(dict)
    for place in map(Path, places):
        for file in sorted(place.rglob("*.py"))[:MOST_FILES]:
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")  # about their escape sequences, not ours
                    tree = ast.parse(file.read_bytes())
                    pieces = _tests(tree) if TEST.search(file.relative_to(place).as_posix()) else _doctests(tree)
                    for piece, tables in pieces:
                        names, values = _read(piece)
                        values = values + [value for name in sorted(names & tables.keys()) for value in _read(tables[name])[1]]
                        for name in names:
                            near[name].update(dict.fromkeys(values))
                        for name, value in _given(piece, tables):
                            given[name][value] = None
            except (OSError, SyntaxError, ValueError, RecursionError):
                continue
    return {name: values for name in near if (values := _mix(list(given.get(name, ())), list(near[name])))}


def _mix(given: list, near: list) -> list:
    """Values that really are its arguments, if there are enough of them, and as many others from nearby.

    The others are often no use, but a test may build its argument from them.
    """
    others = [value for value in near if value not in set(given)]
    room = min(len(given), MOST // 2) if len(given) >= PLENTY else MOST
    others = others[:: len(others) // room + 1]
    return [value for _, value in given[: MOST - len(others)] + others]


def _given(piece: ast.AST, tables: dict[str, ast.AST]) -> Iterator[tuple[str, tuple]]:
    """Yield (name, value) for the arguments in each call, also when they come through a variable or a table."""
    stands_for: dict[str, list[ast.AST]] = defaultdict(list, {name: [table] for name, table in tables.items()})
    calls = []
    for node in ast.walk(piece):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                _bind(target, node.value, stands_for)
        elif isinstance(node, (ast.For, ast.comprehension)):
            for row in _rows(node.iter, tables):
                _bind(node.target, row, stands_for)
        elif isinstance(node, ast.Call):
            calls.append(node)
            if isinstance(node.func, ast.Attribute) and node.func.attr == "parametrize" and len(node.args) > 1:
                _parametrize(node.args[0], _rows(node.args[1], tables), stands_for)
    for call in calls:
        name = call.func.id if isinstance(call.func, ast.Name) else getattr(call.func, "attr", None)
        for argument in [*call.args, *(k.value for k in call.keywords)] if name else ():
            names, values = _read(argument)
            for variable in names & stands_for.keys():
                values = values + [v for source in stands_for[variable] for v in _read(source)[1]]
            yield from ((name, value) for value in values)


def _rows(node: ast.AST, tables: dict[str, ast.AST]) -> list[ast.AST]:
    if isinstance(node, ast.Name):
        node = tables.get(node.id, node)
    return node.elts if isinstance(node, (ast.List, ast.Tuple, ast.Set)) else [node]


def _parametrize(names: ast.AST, rows: list[ast.AST], stands_for: dict[str, list[ast.AST]]) -> None:
    if isinstance(names, ast.Constant) and isinstance(names.value, str):
        targets: list = [ast.Name(n.strip()) for n in names.value.split(",")]
    elif isinstance(names, (ast.List, ast.Tuple)):
        targets = [ast.Name(str(n.value)) for n in names.elts if isinstance(n, ast.Constant)]
    else:
        return
    for row in rows:
        if isinstance(row, ast.Call) and len(targets) > 1:  # pytest.param(...)
            row = ast.Tuple(row.args)
        _bind(targets[0] if len(targets) == 1 else ast.Tuple(targets), row, stands_for)


def _bind(target: ast.AST, value: ast.AST, stands_for: dict[str, list[ast.AST]]) -> None:
    if isinstance(target, ast.Name):
        stands_for[target.id].append(value)
    elif isinstance(target, (ast.Tuple, ast.List)):
        columns = value.elts if isinstance(value, (ast.Tuple, ast.List)) and len(value.elts) == len(target.elts) else None
        for i, part in enumerate(target.elts):
            _bind(part, columns[i] if columns else value, stands_for)


def _read(node: ast.AST) -> tuple[set[str], list]:
    """Every name in a piece of code, and every number and string."""
    names, values = set(), []
    for part in ast.walk(node):
        if isinstance(part, ast.Name):
            names.add(part.id)
        elif isinstance(part, ast.Attribute):
            names.add(part.attr)
        elif isinstance(part, ast.Constant):
            value = part.value.decode(errors="replace") if isinstance(part.value, bytes) else part.value
            short = len(value) <= LONGEST if isinstance(value, str) else type(value) in (int, float) and abs(value) < 1e30
            if short:
                values.append((type(value).__name__, value))  # with its type, because 1 == 1.0
    return names, values


def _tests(tree: ast.Module) -> Iterator[tuple[ast.AST, dict[str, ast.AST]]]:
    """Each test, with the tables written at the top of its file."""
    tables = {}
    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            tables.update({t.id: node.value for t in targets if isinstance(t, ast.Name)})
    waiting = list(tree.body)
    while waiting:
        node = waiting.pop(0)
        if isinstance(node, ast.ClassDef):
            waiting[:0] = node.body
            continue
        yield node, tables


def _doctests(tree: ast.Module) -> Iterator[tuple[ast.AST, dict[str, ast.AST]]]:
    parser = doctest.DocTestParser()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            for example in parser.get_examples(ast.get_docstring(node) or ""):
                try:
                    yield ast.parse(example.source), {}
                except SyntaxError:
                    continue

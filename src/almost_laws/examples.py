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


def gather(places: Iterable[str | Path]) -> dict[str, list]:
    """Return {name: values found near it}, for every name that tests or docstring examples use."""
    found: dict[str, dict] = defaultdict(dict)
    for place in map(Path, places):
        for file in sorted(place.rglob("*.py"))[:MOST_FILES]:
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")  # about their escape sequences, not ours
                    tree = ast.parse(file.read_bytes())
                    pieces = _tests(tree) if TEST.search(file.relative_to(place).as_posix()) else _doctests(tree)
                    for names, values in pieces:
                        for name in names:
                            found[name].update(dict.fromkeys(values))
            except (OSError, SyntaxError, ValueError, RecursionError):
                continue
    return {name: [value for _, value in list(values)[:MOST]] for name, values in found.items() if values}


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


def _tests(tree: ast.Module) -> Iterator[tuple[set[str], list]]:
    """One piece for each test, with the module-level tables it uses."""
    tables = {}
    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            tables.update({t.id: _read(node.value)[1] for t in targets if isinstance(t, ast.Name)})
    waiting = list(tree.body)
    while waiting:
        node = waiting.pop(0)
        if isinstance(node, ast.ClassDef):
            waiting[:0] = node.body
            continue
        names, values = _read(node)
        yield names, values + [value for name in sorted(names & tables.keys()) for value in tables[name]]


def _doctests(tree: ast.Module) -> Iterator[tuple[set[str], list]]:
    parser = doctest.DocTestParser()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            for example in parser.get_examples(ast.get_docstring(node) or ""):
                try:
                    yield _read(ast.parse(example.source))
                except SyntaxError:
                    continue

"""What did a change edit, and what could that affect?

Docstrings, comments, annotations and layout do not count as edits.
"""

import ast
import warnings
from pathlib import Path

DEFINITIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def edited(before: dict[str, str], after: dict[str, str]) -> tuple[list[str], set[str] | None]:
    """Take {module: file} for both sides.

    Return what was edited, by names like `cart.total`, `cart.Cart.add` and `cart._RATES`, and the bare names
    through which any code could notice. None: we cannot tell, so it could be anything.
    """
    found: list[str] = []
    reach: set[str] | None = set()
    code = {side: {name: Path(file).read_bytes() for name, file in files.items()} for side, files in enumerate((before, after))}
    if code[0] == code[1]:
        return found, reach
    every: list[tuple[str, set[str]]] = []  # each piece on either side, and the names it mentions
    for module in dict.fromkeys([*before, *after]):
        sides = [code[side].get(module) for side in (0, 1)]
        try:
            pieces = [_pieces(text) if text is not None else {} for text in dict.fromkeys(sides)]
            every += [(name, _mentions(nodes)) for some in pieces for name, nodes in some.items()]
            if len(pieces) == 1:
                continue
            old, new = ({name: "".join(map(ast.dump, nodes)) for name, nodes in some.items()} for some in pieces)
        except (SyntaxError, ValueError, RecursionError):  # written for another Python, or a very deep table
            if sides[0] != sides[1]:
                found.append(module)
            reach = None
            continue
        names = [name for name in dict.fromkeys([*old, *new]) if old.get(name) != new.get(name)]
        found += dict.fromkeys(f"{module}.{name}" if name else module for name in names if not name.startswith("import "))
        if reach is not None:
            reach = None if "" in names else reach.union(*map(_bare_names, names))
    while reach is not None:
        size = len(reach)
        for name, mentions in every:
            if not reach.isdisjoint(mentions):
                if not name:
                    return found, None  # loose code at the top of a module may do anything with it
                reach |= _bare_names(name)
        if len(reach) == size:
            break
    return found, reach


def _bare_names(piece: str) -> set[str]:
    """Whoever calls a method may only mention the class, or only the method."""
    return set(piece.removeprefix("import ").split("."))


def _pieces(code: bytes) -> dict[str, list[ast.AST]]:
    found: dict[str, list[ast.AST]] = {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # about their escape sequences, not ours
        tree = ast.parse(code)
    for node in _bare(tree).body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                one = ast.ImportFrom(getattr(node, "module", None), [alias], getattr(node, "level", 0))
                found.setdefault(f"import {(alias.asname or alias.name).partition('.')[0]}", []).append(one)
            continue
        if isinstance(node, ast.ClassDef):
            methods = [part for part in node.body if isinstance(part, DEFINITIONS)]
            for method in methods:
                found.setdefault(f"{node.name}.{method.name}", []).append(method)
            node.body = [part for part in node.body if part not in methods]
        target = node.targets[0] if isinstance(node, ast.Assign) else getattr(node, "target", None)
        found.setdefault(getattr(node, "name", None) or getattr(target, "id", ""), []).append(node)
    return found


def _mentions(nodes: list[ast.AST]) -> set[str]:
    found = set()
    for top in nodes:
        for node in ast.walk(top):
            for field in ("id", "attr", "name", "value"):  # a string may be meant for `getattr`
                text = getattr(node, field, None)
                if isinstance(text, str):
                    found.add(text)
    return found


def _bare(tree: ast.Module) -> ast.Module:
    for node in ast.walk(tree):
        if isinstance(node, ast.arg):
            node.annotation = None
        if isinstance(node, DEFINITIONS):
            node.returns = None
        if isinstance(node, (*DEFINITIONS, ast.ClassDef, ast.Module)) and ast.get_docstring(node, clean=False) is not None:
            node.body = node.body[1:]
    return tree

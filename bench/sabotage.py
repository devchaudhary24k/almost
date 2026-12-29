"""Break code on purpose and count how often Almost notices.

    uv run python bench/sabotage.py

Whether a sabotage really changed behaviour is decided by PROBES, written by hand and
unrelated to the inputs Almost generates. Sharing inputs would make the score a formality.
"""

import argparse
import ast
import base64
import copy
import importlib
import inspect
import multiprocessing
import platform
import random
import string
import sys
import tempfile
import time
import types
from pathlib import Path

from almost_laws import guard
from almost_laws.diff import Side, compare
from almost_laws.values import same

SWAPS = {
    ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE, ast.GtE: ast.Gt, ast.Eq: ast.NotEq, ast.NotEq: ast.Eq,
    ast.In: ast.NotIn, ast.NotIn: ast.In, ast.Is: ast.IsNot, ast.IsNot: ast.Is,
    ast.Add: ast.Sub, ast.Sub: ast.Add, ast.Mult: ast.FloorDiv, ast.Div: ast.Mult, ast.FloorDiv: ast.Mult,
}  # fmt: skip


def _data(rng):
    return rng.randbytes(rng.randint(0, 40)) + bytes(rng.choice([0, 0, 0, 1, 4, 5]))  # a85 and b85 treat zeros specially


def _path(rng):
    parts = ["", ".", "..", "a", "b.txt", "archive.tar.gz", ".hidden", "~", "$HOME", "${NOPE}x", "with space", "Ünï"]
    return rng.choice(["", "/", "//"]) + "/".join(rng.choices(parts, k=rng.randint(0, 6))) + rng.choice(["", "/"])


def _numbers(rng):
    return [rng.randint(-50, 50) if rng.random() < 0.7 else rng.uniform(-1e6, 1e6) for _ in range(rng.randint(0, 30))]


def _decoder(encode, **options):
    """Mostly text the decoder should accept, sometimes damaged."""

    def make(rng):
        text = encode(_data(rng))
        if rng.random() < 0.3:
            text = text[: rng.randint(0, len(text))] + rng.choice([b"", b" ", b"\n", b"!", b"=", b"a"])
        if rng.random() < 0.2:
            text = text.lower()
        return (text,), {name: rng.choice(values) for name, values in options.items()}

    return make


def _call(*makers, **options):
    return lambda rng: (tuple(make(rng) for make in makers), {name: rng.choice(values) for name, values in options.items()})


FLAG = (False, True)
ALTCHARS = (None, b"-_")
PROBES = {
    "base64": {
        "b64encode": _call(_data, altchars=ALTCHARS),
        "b64decode": _decoder(base64.b64encode, altchars=ALTCHARS, validate=FLAG),
        "standard_b64encode": _call(_data),
        "standard_b64decode": _decoder(base64.b64encode),
        "urlsafe_b64encode": _call(_data),
        "urlsafe_b64decode": _decoder(base64.urlsafe_b64encode),
        "b32encode": _call(_data),
        "b32decode": _decoder(base64.b32encode, casefold=FLAG, map01=(None, b"L")),
        "b32hexencode": _call(_data),
        "b32hexdecode": _decoder(base64.b32hexencode, casefold=FLAG),
        "b16encode": _call(_data),
        "b16decode": _decoder(base64.b16encode, casefold=FLAG),
        "a85encode": _call(_data, foldspaces=FLAG, wrapcol=(0, 1, 20), pad=FLAG, adobe=FLAG),
        "a85decode": _decoder(base64.a85encode, foldspaces=FLAG, adobe=FLAG),
        "b85encode": _call(_data, pad=FLAG),
        "b85decode": _decoder(base64.b85encode),
        "encodebytes": _call(_data),
        "decodebytes": _decoder(base64.encodebytes),
    },
    "posixpath": {
        **dict.fromkeys("abspath basename dirname expanduser expandvars isabs".split(), _call(_path)),
        **dict.fromkeys("normcase normpath realpath split splitdrive splitext".split(), _call(_path)),
        "join": _call(_path, _path),
        "relpath": _call(_path, _path),
        "commonpath": _call(lambda rng: [_path(rng) for _ in range(rng.randint(0, 4))]),
    },
    "statistics": {
        "median": _call(_numbers),
        "median_low": _call(_numbers),
        "median_high": _call(_numbers),
        "multimode": _call(lambda rng: rng.choice([_numbers(rng), "".join(rng.choices(string.ascii_letters, k=9))])),
        "quantiles": _call(_numbers, n=(4, 1, 10, 100), method=("exclusive", "inclusive")),
    },
}


def source(module: str) -> ast.Module:
    """The module's code, cut down to the probed functions when most of it is something else."""
    real = importlib.import_module(module)
    if module != "statistics":
        return ast.parse(inspect.getsource(real))
    functions = "\n".join(inspect.getsource(getattr(real, name)) for name in PROBES[module])
    return ast.parse(f"from collections import Counter\nfrom statistics import StatisticsError\n{functions}")


def _in_functions(tree: ast.Module, module: str):
    for function in tree.body:
        if isinstance(function, ast.FunctionDef) and (function.name in PROBES[module] or function.name.startswith("_")):
            for node in ast.walk(function):
                yield function, node


def sabotages(module: str) -> list[tuple[str, int]]:
    """Every (kind, position) we could apply. Positions count nodes in walking order."""
    found = []
    for position, (function, node) in enumerate(_in_functions(source(module), module)):
        if isinstance(node, ast.Compare) and type(node.ops[0]) in SWAPS:
            found.append(("comparison", position))
        elif isinstance(node, ast.BinOp) and type(node.op) in SWAPS:
            found.append(("arithmetic", position))
        elif isinstance(node, ast.Constant) and type(node.value) is int:
            found.append(("off by one", position))
        elif isinstance(node, (ast.If, ast.While, ast.IfExp)):
            found.append(("negated condition", position))
        elif isinstance(node, ast.Return) and node.value:
            found.append(("forgotten return", position))
        elif isinstance(node, ast.Assign) and isinstance(node.value, ast.Call) and len(node.value.args) == 1:
            found.append(("skipped step", position))
        elif node is function and function.args.args and not function.name.startswith("_"):
            found += [("wrong when long", position), ("sorts its argument", position)]
    return found


def sabotage(module: str, kind: str, position: int) -> str:
    tree = source(module)
    function, node = list(_in_functions(tree, module))[position]
    if kind == "comparison":
        node.ops[0] = SWAPS[type(node.ops[0])]()
    elif kind == "arithmetic":
        node.op = SWAPS[type(node.op)]()
    elif kind == "off by one":
        node.value += 1
    elif kind == "negated condition":
        node.test = ast.UnaryOp(ast.Not(), node.test)
    elif kind == "forgotten return":
        node.value = ast.Constant(None)
    elif kind == "skipped step":
        node.value = node.value.args[0]
    else:
        name = function.args.args[0].arg
        added = {
            "wrong when long": f"if hasattr({name}, '__len__') and len({name}) > 12: {name} = {name}[:12]",
            "sorts its argument": f"if isinstance({name}, list): {name}.sort()",
        }[kind]
        function.body[:0] = ast.parse(added).body
    return ast.unparse(ast.fix_missing_locations(tree))


def _run(function, args, options):
    args = copy.deepcopy(args)
    try:
        result = guard.call(lambda: (function(*args, **options), args))
    except (Exception, SystemExit, guard.Slow, guard.Dropped) as error:
        return type(error).__name__
    return result  # the arguments too: changing them is behaviour


def _load(code: str) -> types.ModuleType:
    module = types.ModuleType("target")
    exec(compile(code, "target", "exec"), module.__dict__)
    return module


def behaves(module: str, code: str, seed: int, count: int = 300) -> list | None:
    try:
        target = _load(code)
    except Exception:
        return None
    outcomes = []
    for name, make in PROBES[module].items():
        rng = random.Random(f"{seed}:{name}")
        outcomes += [_run(getattr(target, name), *make(rng)) for _ in range(count)]
    return outcomes


def heard(result: dict) -> set[str]:
    """What a comparison reported. A new function is not an alarm."""
    outcomes = {about["outcome"] for about in result["functions"].values()}
    found = {"laws"} if result["broken"] else set()
    found |= {"fewer inputs"} if result["quiet"] else set()
    found |= {"answers"} if "changed" in outcomes else set()
    if outcomes & {"lost", "gone"} or (result["verdict"] == "broken" and result["reason"]):
        found.add("lost")
    assert bool(found) == (result["verdict"] in ("broken", "changed")), result["verdict"]
    return found


HEADINGS = ("total", "reported", "answers", "laws", "lost", "only laws", "missed")
_intact: dict = {}


def attempt(job: tuple) -> dict:
    module, kind, position, tries, seed = job
    if module not in _intact:
        if not _intact:
            guard.install()
        code = ast.unparse(source(module))
        _intact[module] = code, behaves(module, code, seed)
    intact, expected = _intact[module]
    code = intact if kind == "nothing" else sabotage(module, kind, position)
    behaviour = behaves(module, code, seed)
    with tempfile.TemporaryDirectory() as directory:
        sides = []
        for name, text in (("before", intact), ("after", code)):
            sides.append(Path(directory, name))
            sides[-1].mkdir()
            (sides[-1] / "target.py").write_text(text)
        result = compare("target", Side([sides[0]]), Side([sides[1]]), tries=tries, patience=4)
    changed = behaviour is None or not all(map(same, expected, behaviour))
    row = {"module": module, "kind": kind, "position": position, "changed": changed}
    return {**row, "heard": sorted(heard(result)), "verdict": result["verdict"]}


def _print_row(name: str, rows: list[dict]) -> None:
    columns = [
        len(rows),
        sum(bool(row["heard"]) for row in rows),
        *(sum(kind in row["heard"] for row in rows) for kind in ("answers", "laws", "lost")),
        sum(row["heard"] == ["laws"] for row in rows),
        sum(not row["heard"] for row in rows),
    ]
    print(f"{name:20}" + "".join(f"{column:>11}" for column in columns))


def _where(row: dict) -> str:
    function, _ = list(_in_functions(source(row["module"]), row["module"]))[row["position"]]
    return f"{row['module']}.{function.name}: {row['kind']} (#{row['position']})"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--count", type=int, default=40, help="sabotages per module")
    parser.add_argument("--tries", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=0, help="picks the sabotages and the probes")
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--misses", action="store_true", help="list the sabotages Almost missed")
    options = parser.parse_args()
    started = time.monotonic()
    jobs = []
    for module in PROBES:
        jobs.append((module, "nothing", 0, options.tries, options.seed))
        possible = sabotages(module)
        chosen = random.Random(f"{options.seed}:{module}").sample(possible, min(options.count, len(possible)))
        jobs += [(module, *one, options.tries, options.seed) for one in chosen]
    with multiprocessing.get_context("spawn").Pool(options.jobs) as pool:
        rows = pool.map(attempt, jobs, chunksize=1)

    controls = [row for row in rows if row["kind"] == "nothing"]
    rows = [row for row in rows if row["kind"] != "nothing"]
    changed = [row for row in rows if row["changed"]]
    print(f"Python {platform.python_version()}, seed {options.seed}, {len(rows)} sabotages, {time.monotonic() - started:.0f} s\n")
    print(f"{'changed behaviour':20}" + "".join(f"{n:>11}" for n in HEADINGS))
    for field in ("module", "kind"):
        for name in sorted({row[field] for row in changed}):
            _print_row(name, [row for row in changed if row[field] == name])
        print()
    _print_row("all", changed)
    print("\nanswers, laws, lost: what the report contained. only laws: nothing else in it would have told you.")
    unchanged = [row for row in rows if not row["changed"]]
    print(f"\nProbes saw no change: {len(unchanged)}. Almost spoke anyway: {sum(bool(row['heard']) for row in unchanged)}")
    for row in unchanged:
        if row["heard"]:
            print(f"  {_where(row)}: {', '.join(row['heard'])}")
    alarms = [row["module"] for row in controls if row["changed"] or row["verdict"] != "same"]
    print(f"\nIdentical code compared with itself: {f'NOT QUIET for {alarms}' if alarms else 'quiet'}")
    if options.misses:
        print("\nMissed:")
        for row in changed:
            if not row["heard"]:
                print(f"  {_where(row)}")
    sys.exit(bool(alarms))


if __name__ == "__main__":
    main()

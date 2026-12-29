"""Point Almost at real commits. How often does it speak when it should be quiet?

    uv run python bench/history.py select    # apply RULE.md, write commits.json, compare nothing
    uv run python bench/history.py run       # compare both sides of every chosen commit

RULE.md says how commits are chosen. It and commits.json were committed before the first run.
"""

import argparse
import ast
import concurrent.futures
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from sabotage import heard

from almost_laws.diff import Side, compare

HERE = Path(__file__).parent
CHOSEN = HERE / "commits.json"
GITHUB = "https://github.com/"
# repository: (package, the commit to look back from)
LIBRARIES = {
    "mahmoud/boltons": ("boltons", "d31d821d56c8f7756af9c30a864077f2e5855321"),
    "python-humanize/humanize": ("humanize", "5455ef847853c62582bcb03092e85b042ab45ad8"),
    "more-itertools/more-itertools": ("more_itertools", "a49d0c5db3087f8788b0c0c9cf11769e1240850d"),
    "pypa/packaging": ("packaging", "914ad35fce39be11e4c997aea03cfb57537f60aa"),
    "kjd/idna": ("idna", "90dd38fc89ac02e34ca94e679f90b70945342149"),
}
PRACTICE = {
    "pytoolz/toolz": ("toolz", "451af60dec590a6010e2babdbf391ea8f815122f"),
}
QUIET = re.compile(
    r"\b(refactor\w*|clean\s?-?up\w*|simplif\w*|renam\w*|moderni[sz]\w*|lint\w*|ruff|pyupgrade|typing|optimi[sz]\w*)\b", re.I
)
LOUD = re.compile(r"\b(fix\w*|bug\w*|incorrect\w*|wrong\w*|regression\w*)\b", re.I)
PER_CLASS = 8
LOOK_BACK = 2000
MAX_MODULES = 3
COMPARE_SECONDS = 240


def git(repository: Path, *arguments: str, text: bool = True):
    return subprocess.run(["git", "-C", str(repository), *arguments], check=True, capture_output=True, text=text).stdout


def clone(name: str, directory: Path) -> Path:
    target = directory / name.replace("/", "_")
    if not target.exists():
        subprocess.run(
            ["git", "clone", "-q", "--single-branch", "--no-tags", "--no-checkout", GITHUB + name, str(target)], check=True
        )
    return target


def title(message: str) -> str:
    """A merged pull request keeps its title on the first line after GitHub's own."""
    lines = [line for line in message.splitlines() if line.strip()] or [""]
    return lines[1] if lines[0].startswith("Merge pull request") and len(lines) > 1 else lines[0]


def expectation(subject: str) -> str | None:
    quiet, loud = bool(QUIET.search(subject)), bool(LOUD.search(subject))
    return None if quiet == loud else "quiet" if quiet else "loud"


def skeleton(code: str) -> str:
    """The code without docstrings, annotations, comments or layout: what can change behaviour."""
    tree = ast.parse(code)
    for node in ast.walk(tree):
        if isinstance(node, ast.arg):
            node.annotation = None
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            node.returns = None
        documented = isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module))
        if documented and ast.get_docstring(node) is not None:
            node.body = node.body[1:]
    return ast.dump(tree)


def changed_modules(repository: Path, package: str, commit: str) -> tuple[list[str], bool]:
    """Public modules whose code changed, and whether a test changed too."""
    listing = git(repository, "diff", "--name-status", "--no-renames", f"{commit}^1", commit)
    changes = [line.split("\t") for line in listing.splitlines()]
    modules = []
    for status, path in changes:
        found = re.fullmatch(rf"(?:src/)?({package}/.+)\.py", path)
        if status != "M" or not found or any(part.startswith("_") or part.startswith("test") for part in found[1].split("/")):
            continue
        before, after = (skeleton(git(repository, "show", f"{side}:{path}")) for side in (f"{commit}^1", commit))
        if before != after:
            modules.append(found[1].replace("/", "."))
    return modules, any("test" in path for _, path in changes)


def imports(repository: Path, package: str, commit: str, modules: list[str]) -> bool:
    """Old commits may not run on this Python. This looks at nothing but whether the import works."""
    with tempfile.TemporaryDirectory() as directory:
        for side in ("^1", ""):
            root = checkout(repository, package, commit + side, Path(directory) / (side or "new"))
            code = f"import sys; sys.path.insert(0, sys.argv[1]); import {', '.join(modules)}"
            command = [sys.executable, "-W", "ignore", "-c", code, str(root)]
            if subprocess.run(command, capture_output=True, cwd=directory, timeout=60).returncode:
                return False
    return True


def select(libraries: dict, directory: Path) -> list[dict]:
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        found = pool.map(lambda name: _select_from(name, *libraries[name], directory), libraries)
        return [commit for commits in found for commit in commits]


def _select_from(name: str, package: str, head: str, directory: Path) -> list[dict]:
    chosen = []
    repository = clone(name, directory)
    log = git(repository, "log", "--first-parent", f"-{LOOK_BACK}", "--format=%H%x00%P%x00%B%x01", head)
    wanted = {"quiet": PER_CLASS, "loud": PER_CLASS}
    for entry in log.split("\x01"):
        if not entry.strip() or not any(wanted.values()):
            continue
        commit, parents, message = entry.strip().split("\x00")
        subject = title(message)
        expected = expectation(subject)
        if not expected or not wanted[expected] or not parents:
            continue
        try:
            modules, tested = changed_modules(repository, package, commit)
        except SyntaxError:
            continue
        if not 1 <= len(modules) <= MAX_MODULES or (expected == "loud" and not tested):
            continue
        if not imports(repository, package, commit, modules):
            continue
        wanted[expected] -= 1
        chosen.append({"library": name, "commit": commit, "expected": expected, "title": subject, "modules": modules})
    print(f"{name}: {PER_CLASS - wanted['quiet']} quiet, {PER_CLASS - wanted['loud']} loud", file=sys.stderr)
    return chosen


def checkout(repository: Path, package: str, commit: str, target: Path) -> Path:
    """The package as it was at `commit`. Returns the directory to import it from."""
    top = git(repository, "ls-tree", "--name-only", commit).splitlines()
    path = package if package in top else f"src/{package}"
    target.mkdir()
    subprocess.run(["tar", "-x", "-C", str(target)], input=git(repository, "archive", commit, path, text=False), check=True)
    root = (target / path).parent
    version = root / package / "_version.py"
    if not version.exists():  # some projects generate it when they build
        version.write_text('__version__ = version = "0"\n__version_tuple__ = version_tuple = (0,)\n')
    return root


def compare_with_a_limit(module: str, before: Path, after: Path) -> dict:
    command = [sys.executable, __file__, "one", module, str(before), str(after)]
    child = subprocess.Popen(command, stdout=subprocess.PIPE, text=True, start_new_session=True)
    try:
        return json.loads(child.communicate(timeout=COMPARE_SECONDS)[0])
    except subprocess.TimeoutExpired:
        os.killpg(child.pid, signal.SIGKILL)  # its workers too
        child.communicate()
        return {"module": module, "verdict": "no comparison", "reason": f"longer than {COMPARE_SECONDS} s"}


def pieces(code: str) -> dict[str, str]:
    """The code of a module by what it belongs to: `function f`, `private function _f`, `method C.m`, `class C`, `the rest`."""
    found: dict[str, str] = {}
    for node in ast.parse(code).body:
        parts = [("the rest", node)]
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            parts = [(f"{'private ' if node.name.startswith('_') else ''}function {node.name}", node)]
        elif isinstance(node, ast.ClassDef):
            named = {part: getattr(part, "name", None) for part in node.body}
            parts = [(f"method {node.name}.{name}" if name else f"class {node.name}", part) for part, name in named.items()]
        for name, part in parts:
            found[name] = found.get(name, "") + skeleton(ast.unparse(part))
    return found


def edited(module: str, old: Path, new: Path) -> list[str]:
    before, after = (pieces((root / f"{module.replace('.', '/')}.py").read_text()) for root in (old, new))
    return sorted(name for name in before.keys() | after.keys() if before.get(name) != after.get(name))


def examine(chosen: dict, package: str, repository: Path) -> dict:
    row = {**chosen, "heard": [], "unstable": [], "edited": {}, "results": []}
    with tempfile.TemporaryDirectory() as directory:
        old = checkout(repository, package, f"{chosen['commit']}^1", Path(directory) / "old")
        new = checkout(repository, package, chosen["commit"], Path(directory) / "new")
        for module in chosen["modules"]:
            result = compare_with_a_limit(module, old, new)
            row["results"].append(result)
            row["edited"][module] = edited(module, old, new)
            if result["verdict"] in ("broken", "changed"):
                row["heard"] += sorted(heard(result))
                if compare_with_a_limit(module, old, old)["verdict"] in ("broken", "changed"):  # it objects to no change at all
                    row["unstable"].append(module)
    return row


def verdict(row: dict) -> str:
    verdicts = {result["verdict"] for result in row["results"]}
    if row["heard"]:
        return "spoke"
    return "could not look" if "no comparison" in verdicts else "quiet" if "same" in verdicts else "nothing to look at"


def run(libraries: dict, chosen: list[dict], directory: Path, jobs: int) -> list[dict]:
    repositories = {name: clone(name, directory) for name in {row["library"] for row in chosen}}
    rows = []
    with concurrent.futures.ThreadPoolExecutor(jobs) as pool:
        waiting = [pool.submit(examine, one, libraries[one["library"]][0], repositories[one["library"]]) for one in chosen]
        for done in concurrent.futures.as_completed(waiting):
            row = done.result()
            rows.append(row)
            print(f"[{len(rows)}/{len(chosen)}] {row['library']} {row['commit'][:9]} {verdict(row)}", file=sys.stderr, flush=True)
    return sorted(rows, key=lambda row: (row["library"], row["expected"], row["commit"]))


def reach(row: dict) -> str:
    """Did the commit edit a public function, and could Almost check one of those it edited?"""
    outcomes = {name: about["outcome"] for result in row["results"] for name, about in result["functions"].items()}
    names = [f"{module}.{piece[9:]}" for module, some in row["edited"].items() for piece in some if piece.startswith("function ")]
    if any(outcomes.get(name) in ("same", "changed", "laws only", "lost") for name in names):
        return "one it could check"
    return "only ones it could not check" if names else "none"


def print_reach(rows: list[dict]) -> None:
    kinds = ("one it could check", "only ones it could not check", "none")
    print(f"{'Public functions the commit edited:':44}" + "".join(f"{name:>30}" for name in kinds))
    for expected in ("quiet", "loud"):
        some = [reach(row) for row in rows if row["expected"] == expected]
        print(f"{f'should be {expected}':44}" + "".join(f"{some.count(name):>30}" for name in kinds))


def print_table(rows: list[dict]) -> None:
    verdicts = ("spoke", "quiet", "nothing to look at", "could not look")
    print(f"{'':44}" + "".join(f"{name:>20}" for name in verdicts))
    for expected in ("quiet", "loud"):
        for library in [*sorted({row["library"] for row in rows}), "all"]:
            some = [verdict(row) for row in rows if row["expected"] == expected and library in (row["library"], "all")]
            print(f"should be {expected:6}{library:28}" + "".join(f"{some.count(name):>20}" for name in verdicts))
        print()


def main() -> None:
    if sys.argv[1:2] == ["one"]:
        print(json.dumps(compare(sys.argv[2], Side([sys.argv[3]]), Side([sys.argv[4]]))))
        return
    sys.setrecursionlimit(20_000)  # idna keeps a data table that nests deeper than the usual 1000
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("select", "run"))
    parser.add_argument("--practice", action="store_true", help="use a library outside the sample, to test this script")
    parser.add_argument("--clones", type=Path, help="keep clones here; otherwise they are deleted at the end")
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--out", type=Path, help="write every finding here as JSON")
    options = parser.parse_args()
    libraries = PRACTICE if options.practice else LIBRARIES
    started = time.monotonic()
    with tempfile.TemporaryDirectory() as temporary:
        directory = (options.clones or Path(temporary)).resolve()
        if options.command == "select" or options.practice:
            chosen = select(libraries, directory)
            if not options.practice:
                CHOSEN.write_text(json.dumps(chosen, indent=1, ensure_ascii=False) + "\n")
        else:
            chosen = json.loads(CHOSEN.read_text())
        if options.command == "run":
            rows = run(libraries, chosen, directory, options.jobs)
            print_table(rows)
            print_reach(rows)
            print(f"{len(rows)} commits, {time.monotonic() - started:.0f} s")
            if options.out:
                options.out.write_text(json.dumps(rows, indent=1))


if __name__ == "__main__":
    main()

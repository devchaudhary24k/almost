import argparse
import json
import os
import sys
from pathlib import Path

from almost_laws import __doc__ as about
from almost_laws import revisions
from almost_laws.diff import Side, compare
from almost_laws.find import describe, summarize
from almost_laws.screen import render
from almost_laws.survey import SurveyError, survey


def project_python() -> str:
    """Almost is usually installed away from the project, so look for the Python that can import it."""
    for place in (os.environ.get("VIRTUAL_ENV"), ".venv"):
        if place and (python := Path(place, "bin", "python")).exists():
            return str(python.absolute())
    return sys.executable


def arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="almost", description=about)
    commands = parser.add_subparsers(dest="command", required=True)
    find = commands.add_parser("find", help="find the laws a module obeys, and almost obeys")
    diff = commands.add_parser("diff", help="say which promises changed since this branch started")
    for command in (find, diff):
        command.add_argument("module", help="an importable module or package, like `textwrap`")
        command.add_argument("--path", action="append", default=[], help="directory to import it from; repeatable")
        command.add_argument("--python", help="the Python that can import it; default: the active or local virtual environment")
        command.add_argument("--tries", type=int, default=1000)
        command.add_argument("--json", action="store_true", help="print everything as JSON")
    find.add_argument("--all", action="store_true", help="list every law on its own, even the dull ones")
    diff.add_argument("--base", default="origin/HEAD", help="branch or commit to compare with; default: %(default)s")
    diff.add_argument("--before-python", help="another Python for the old version, if its dependencies differ")
    return parser.parse_args(argv)


def find(options: argparse.Namespace) -> int:
    report = survey(options.module, options.path, options.tries, python=options.python or project_python())
    if options.json:
        print(json.dumps(report, indent=2))
        return 0
    if options.all:
        for status, title in (("almost", "Almost laws (look here first)"), ("held", "Laws")):
            laws = [law for law in report["laws"] if law["status"] == status]
            print(f"{title}: {len(laws)}\n")
            for law in laws:
                print(f"  {describe(law)}\n")
    else:
        print(summarize(report))
    for name, reason in report["skipped"].items():
        print(f"skipped {name}: {reason}")
    for name, reason in report["unjudged"].items():
        print(f"not judged {name}: {reason}")
    return 0


def diff(options: argparse.Namespace) -> int:
    here = Path.cwd()
    root = revisions.root(here).resolve()
    paths = [Path(p).resolve() for p in options.path] or [root / "src" if (root / "src").is_dir() else root]
    for path in paths:
        if not path.is_relative_to(root):
            raise revisions.GitError(f"{path} is outside this repository, so it has no older version")
    commit = revisions.fork_point(root, options.base)
    python = options.python or project_python()
    with revisions.unpacked(root, commit) as tree:
        revisions.add_generated(root, tree, [path / options.module.partition(".")[0] for path in paths])
        before = Side([tree / path.relative_to(root) for path in paths], options.before_python or python)
        result = compare(options.module, before, Side(paths, python), options.tries, examples=[tree])
    result["base"] = commit
    result["dependencies_changed"] = not options.before_python and revisions.dependencies_changed(root, commit)
    if options.json:
        print(json.dumps(result, indent=2))
    else:
        print(render(result))
        if result["dependencies_changed"]:
            print("A dependency file changed too, but both versions ran with the same packages (see --before-python).")
    return 2 if result["verdict"] == "no comparison" else 0


def main(argv: list[str] | None = None) -> int:
    options = arguments(argv)
    try:
        return {"find": find, "diff": diff}[options.command](options)
    except (SurveyError, revisions.GitError) as error:
        print(error, file=sys.stderr)
        return 2

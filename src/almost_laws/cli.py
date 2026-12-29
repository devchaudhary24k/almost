import argparse
import json
import sys

from almost_laws.find import describe, summarize
from almost_laws.survey import SurveyError, survey


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="almost", description=__import__("almost_laws").__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    find = commands.add_parser("find", help="find the laws a module obeys, and almost obeys")
    find.add_argument("module", help="an importable module or package, like `textwrap`")
    find.add_argument("--path", action="append", default=[], help="directory to import it from; repeatable")
    find.add_argument("--tries", type=int, default=1000)
    find.add_argument("--json", action="store_true", help="print the whole survey as JSON")
    find.add_argument("--all", action="store_true", help="list every law on its own, even the dull ones")
    options = parser.parse_args(argv)
    try:
        report = survey(options.module, options.path, options.tries)
    except SurveyError as error:
        print(error, file=sys.stderr)
        return 2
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
    return 0

"""Show what the commits in RESULTS.md really did: run the same line on both sides and print both answers.

    uv run python bench/replay.py

Almost is not involved. This is the evidence for the labels.
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from history import CHOSEN, LIBRARIES, checkout, clone

SPOKE = [
    ("22ebb73b", "import idna.idnadata as d", "len(d.joining_types())"),
    ("3a26791e", "import idna.compat as c", "hasattr(c, 'IDNAError'), hasattr(c, 'check_label')"),
    ("701288b1", "import idna.codec as c", "hasattr(c, 'getregentry')"),
]
# Almost was quiet, but one call to a public function with one or two simple arguments shows the fix.
MISSED = [
    ("5b782966", "from idna.core import check_label", "check_label('\\u0628\\u200c\\U0003ffff')"),
    ("b54576b1", "from idna.core import check_label", "check_label('a\\u200db')"),
    ("1e61524a", "from boltons.strutils import singularize", "singularize('glass')"),
    ("ead236e2", "from boltons.iterutils import backoff_iter", "list(backoff_iter(1, 1, factor=1.0))"),
    ("08dca284", "from more_itertools import chunked_even", "list(chunked_even([1, 2, 3], 0))"),
    ("c0ede7fc", "from more_itertools import all_unique", "all_unique([1, 2], key=FalseyKey())"),
    ("08cf2c30", "from humanize import fractional", "fractional(2.9999999)"),
    ("318888db", "from humanize import naturaltime", "naturaltime(-1e11)"),
    ("392aef70", "from humanize import naturaldelta", "naturaldelta(86400 * 365 * 2.9)"),
    ("984526c0", "from humanize import intcomma", "intcomma(10**400)[:9]"),
    ("ca892b36", "from humanize import intword", "intword(10**24 - 1)"),
    ("e46732ed", "from humanize import metric", "metric(9.999)"),
]
ASK = """
import sys
sys.path.insert(0, sys.argv[1])
class FalseyKey:
    def __call__(self, x): return 0
    def __bool__(self): return False
exec(sys.argv[2])
try:
    print(repr(eval(sys.argv[3])))
except Exception as error:
    print(f"raises {type(error).__name__}: {str(error)[:60]}")
"""


def main() -> None:
    chosen = {one["commit"][:8]: one for one in json.loads(CHOSEN.read_text())}
    with tempfile.TemporaryDirectory() as directory:
        for title, some in (("Almost spoke", SPOKE), ("Almost was quiet", MISSED)):
            print(f"{title}\n")
            for commit, setup, line in some:
                one = chosen[commit]
                repository = clone(one["library"], Path(directory))
                print(f"  {one['library']} {commit}: {one['title'][:80]}\n    {line}")
                for side, name in (("^1", "before"), ("", "after")):
                    package = LIBRARIES[one["library"]][0]
                    root = checkout(repository, package, one["commit"] + side, Path(directory) / f"{commit}-{name}")
                    command = [sys.executable, "-W", "ignore", "-c", ASK, str(root), setup, line]
                    answer = subprocess.run(command, capture_output=True, text=True, cwd=directory, timeout=60)
                    print(f"      {name:7}{answer.stdout.strip() or answer.stderr.strip().splitlines()[-1]}")
                print()


if __name__ == "__main__":
    main()

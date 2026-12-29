# The second test

The first test is in `RESULTS.md`: Almost found none of the fixes. This is the only other one. It was prepared before the new version was
finished, by someone who does not work on that version. The libraries and commits stay secret until the result is published.

## The bar

There are 40 loud commits and 33 quiet ones. Almost passes if **both** are true:

- it reports at least **5 of the 40** fixes;
- it raises at most **2 false alarms** on the 33 quiet commits.

Otherwise the project stops, and the README says that the idea did not work. There is no third test.

## Libraries

Drawn at random from the 3000 most downloaded packages on PyPI, with a secret seed, and tried in that order until both groups are
full. A library is used if:

- it is pure Python, has a public GitHub repository, and has one package in the usual place;
- it installs on Python 3.12 from wheels, with its dependencies;
- its history since 2022 clones within 4 minutes and takes less than 200 MB;
- it has commits since 2022 that fit the rules below.

Nobody looks at whether the code is made of functions or classes. Everything used or surveyed so far is excluded, and so is the
standard library. One library gives at most 3 commits of each kind.

## Commits

Commits are read from the newest back, along the first parent. Each must change code in one to three modules of the package, after
docstrings, function annotations, comments and layout are ignored. Private modules count. Commits that add, delete or rename a module are skipped, and so
are reverts. The changed modules must import on both sides.

The first test trusted titles too much: "mypy bug" counted as a fix, and removing a public name counted as quiet. So now:

- **Loud:** the title talks about a fix or a bug, **and the commit's own tests prove it.** At least one test in the test files it changed must fail
  on the old code and pass on the new code, twice in a row. A test that could not even be collected on the old code does not count.
- **Quiet:** the title talks about refactoring, cleanup, simplification, typing, linting or optimizing, and not about fixing, adding,
  removing or deprecating. The commit touches no tests. Every public function, class and class attribute of the changed modules still exists.

## Running it

For each commit, a repository with only the old and the new version is made, and one command is run in it:
`almost diff PACKAGE --base HEAD~1 --path ... --python ...`. That is the whole package, with default settings, the library's real dependencies, no network,
and 5 minutes.

The old version is the complete parent commit, tests included, because `almost diff` takes inputs from the old tests and docstrings. The commit's
new or changed tests would give the answer away, so they are left out: the new version carries the old tests.

**Only what the command prints counts,** because that is all a reviewer sees. Running out of time counts as silence.

## What counts as reported

A fix is reported if all of these are true:

1. The output shows a specific call, or a law with an input, whose result differs between the two versions.
2. Running that call on both versions, without Almost, shows the same difference.
3. The fix causes it: undoing only the lines that make the proving tests pass brings the old result back.

Saying that something is new, gone, or cannot be checked does not count. Nor does a true report about another part of the same commit.

## What counts as a false alarm

Every quiet commit where Almost says that something differs, broke, was lost, is gone or can be tested on fewer inputs. The author did
not expect to hear anything, so **all of them count against the bar**, true or not. This leaves nothing to argue about afterwards.

They are reported in separate groups:

1. **False:** the difference cannot be repeated without Almost.
2. **A public name was removed or renamed.** The selection rule removes most of these, but not in modules the commit did not edit.
3. **A real change of behaviour that the author called a cleanup,** with a note on whether the code was ever meant to take that input.

A commit counts once, however much is said about it. Saying that something is new or could not be checked is not an alarm.

A quiet result means little if Almost never looked. The number of quiet commits where it checked an edited function or method is reported next to
the false alarms.

## If something goes wrong

- If the harness fails on a commit for a reason unrelated to Almost, the failure is reported. A loud one counts as not reported.
- If a label is in doubt, it goes against Almost, and the doubt is written down.
- Almost may not be changed between the first and the last commit of the run. The run happens once.

## Proof that the list did not change

The list was finished on 30 December 2026: 40 loud and 33 quiet commits from 27 libraries. Each library was then installed again from its pinned
versions, and every import and every proving test gave the same result. Almost has not been run on any of them.

| File | SHA-256 |
|---|---|
| `list.json`: libraries, commits, proving tests, dependency versions, seed | `f21284becd54e21d88ec24b9d929ce8c6cc847a37436e016d3de1f6813e1a107` |
| `exam.py`: the script that chose them and will run the test | `b0b777f57a41f30a9d0226a317ab958b9502db494605e20c6e2d97c48a24414c` |

The list contains the secret seed and a random salt, so its hash cannot be matched by guessing libraries. Both files are published with the result. If the script
has to be repaired before then, the change is published too. The list does not change.

The hash proves that the list did not change. It cannot prove that nobody read it: the files are outside this repository, but on the same
machine and account that the builders use.

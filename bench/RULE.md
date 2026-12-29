# How the real commits are chosen

Written before Almost was run on any of these libraries. If the rule changes after a run,
the change and the reason go at the bottom, and both results are kept.

## Libraries

boltons, humanize, more-itertools, packaging and idna. They are well known, written in pure Python,
have no required dependencies, and expose plain functions in modules. The last point favours Almost: a
library made of classes would give it nothing to look at, and this says nothing about how it does there.
`history.py` pins the commit each one is read from.

## Commits

Walk back along the first parent from the pinned commit, at most 2000 commits. The title is the first line of the message, or
the pull request's title for a merge. Take the newest 8 of each class per library.

- **Should be quiet:** the title says refactor, cleanup, simplify, rename, modernize, lint, ruff, pyupgrade, typing or optimize.
- **Should be loud:** the title says fix, bug, incorrect, wrong or regression, and the commit also touches a test.
- A title that matches both classes is skipped.

In both classes the changed modules must import before and after the commit on the Python running the benchmark (3.12), and the
commit must change code in one to three existing public modules, after docstrings, function annotations, comments and
layout are ignored. Without that, documentation commits would make Almost look calm for free.
Files whose name starts with `_`, including `__init__.py`, do not count, so a change that is
only in a private file is not measured.

## Scoring

Almost compares only the changed modules, before and after, with default settings. A commit gets one of four results: it
spoke, it was quiet, it found nothing it could check, or it could not make the comparison. The last two are always reported and never counted as
"quiet".

A title is only a guess about behaviour, so everything Almost says about a "quiet" commit is checked by hand: call both
versions with the counterexample.

- **False alarm:** both versions behave the same.
- **True but unwelcome:** behaviour differs, on input nobody would pass.
- **Real change:** behaviour differs on input someone could pass, whatever the title claimed.

When Almost speaks, the old version is also compared with itself. If that speaks too, the finding is
marked unstable and counts as a false alarm.

For "loud" commits, silence is a miss only if the fix is in reach: a public function with one or two required arguments of
kinds Almost can generate. The other misses are listed as out of reach.

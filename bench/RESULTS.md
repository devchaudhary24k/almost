# Results

Almost at `5304ee2`, Python 3.12.16.

## Real commits: 40 meant to be loud, and Almost found none of the fixes

`history.py run` compared both sides of the 73 commits in `commits.json`, which `RULE.md` chose before any comparison was run.
Raw results are in `history.json`. A second full run gave the same verdict for every commit.

| | Spoke | Quiet | Nothing it could check |
|---|---|---|---|
| 40 that should be loud | 1 | 30 | 9 |
| 33 that should be quiet | 2 | 23 | 8 |

Every commit imported and compared without an error, so nothing was lost to the harness.

**The one loud commit does not count as a find.** In idna `701288b1`, Almost noticed that a public function had gone. That is
true, but the commit's title only matched the rule because it mentions a "mypy bug".

**No false alarms, but little was tested.** Both "quiet" commits it spoke about did remove public names:

| Commit | Title | What Almost said | Label |
|---|---|---|---|
| idna `3a26791e` | Format code using `ruff` | 14 functions are gone from `idna.compat` | True but unwelcome: they were re-exports |
| idna `22ebb73b` | Structure optimizations | `joining_types` is gone from `idna.idnadata` | True but unwelcome: it became a dict in an internal data module |

In both cases the title was wrong and Almost was right, but few reviewers would thank it. Only 10 of the 33 commits edited a public
function that Almost could check, so "no false alarms" rests on 10 commits, not 33.

### Why it was silent

Most real changes are out of its sight:

| Public functions the commit edited | Loud | Quiet | All 73 |
|---|---|---|---|
| At least one that Almost could check | 6 | 10 | 16 |
| Only ones it could not check | 16 | 7 | 23 |
| None: the change is in classes, private functions or data | 18 | 16 | 34 |

Three quarters of the functions it met were "unchecked" (1700 of 2275, counting a function again for each commit).
In 1046 of those 1700 the reason was that the answers could not be compared or changed from call to call. more-itertools, where
most functions return iterators, dominates that number.

The 40 loud commits, sorted by hand:

| Where the fix was | Commits |
|---|---|
| In a class | 15 |
| **In reach by the rule: a public function with one or two simple required arguments** | **12** |
| In a function with no required arguments, or with three | 5 |
| In a private function whose effect does not show through a simple public one | 3 |
| In translations or a data table | 3 |
| Not visible on Python 3.12 | 1 |
| Not a fix (the one it spoke about) | 1 |

The 12 in reach are the real misses. `replay.py` shows each one: the same call on both sides, with different answers.

| Why Almost missed it | Commits |
|---|---|
| It does not understand a type hint, such as an alias for `float \| str` or `timedelta \| float` | humanize `08cf2c30`, `318888db`, `392aef70`, `984526c0`, `ca892b36` |
| It ignores validators: functions that return nothing or raise | idna `5b782966`, `b54576b1` |
| It does not compare iterators | boltons `ead236e2`, more-itertools `08dca284` |
| It tried 1000 inputs and none was the right one (`"glass"`, `9.999`) | boltons `1e61524a`, humanize `e46732ed` |
| The fix is behind an optional argument | more-itertools `c0ede7fc` |

Removing one obstacle may only reveal the next: `intword` also needs a number near 10^24.

## Sabotage: 92 of 99

`sabotage.py`, seed 0, 120 sabotages. It took 95 to 170 seconds, depending on what else the machine was doing.

| Almost at | Changed behaviour | Reported | Only a law told you | Missed |
|---|---|---|---|---|
| `93cedb3`, laws only (draft of this script) | 98 | 37 | - | 61 |
| `c0edf30`, answers and laws compared | 99 | 84 | 19 | 15 |
| `5304ee2`, better inputs | 99 | 92 | 8 | 7 |

The rows use the same 120 sabotages. One probe was improved after the first row, because Almost had found a real change that the
probe missed. At `5304ee2`, Almost also reported two sabotages that the probes saw no change in. Both were real changes.

Before this script existed, a rough version of it, with other sabotages, scored 44 of 119.

**Do not quote 92 of 99 as how good Almost is.** The same version found none of the real fixes. The sabotage score is measured on
three modules that suit Almost and that it was developed against. It is useful for noticing when a change makes Almost worse.

## Conclusion

As it stands, Almost is not worth installing on a library like these five. It would have been silent on every fix we looked at, and
its silence does not mean much, because it usually had not looked at the changed code.

The idea is not disproved. The comparison works where it can look: no false alarm was found, and it catches most sabotage in
functions it can call. What fails is reach. But reach has a ceiling: with every obstacle above removed, plain functions would still
cover only about 12 of these 40 fixes. Classes hold 15.

What we would change, by how many of these misses it touches:

1. Resolve type aliases and use the parts of a union we understand (5 commits).
2. Treat "raises or returns" as an answer, so that validators can be checked (2).
3. Compare iterators by their first items (2, and the most common reason a function is unchecked).
4. Say plainly when none of the edited functions could be checked. In 23 of these 73 commits that was the whole story for public
   functions, and in 34 more no public function was edited at all.
5. Try optional arguments, and take constants and words from the code as inputs (3, less certain).
6. Look at classes. This is the largest group and the largest piece of work.
7. When a name still exists but is no longer a function, do not say it is gone.

These 73 commits can no longer serve as a fair test, because we now know the answers. Test the next version on new libraries, with
a bar set beforehand. A suggestion: of 40 new fixes, report at least 5, with at most 2 false alarms among 33 quiet commits.
If it misses that bar, stop.

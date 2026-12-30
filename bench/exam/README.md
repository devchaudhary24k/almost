# Result of the second test: failed

Almost at `3b78562749397d91ee62f2980a76b8201c8a2c69`, judged by the rule in `../EXAM.md`, which was fixed before the run.

| | Bar | Result | |
|---|---|---|---|
| Real fixes reported | at least 5 of 40 | **1 of 40** | **failed** |
| False alarms on quiet commits | at most 2 of 33 | 1 of 33 | met |

Both had to be met. By the terms set beforehand, the project stops.

## What happened

| | Loud (40) | Quiet (33) |
|---|---|---|
| Reported the fix | 1 | - |
| Said something else, and it was false | 3 | 1 |
| Said that none of the edited code could be checked | 22 | 18 |
| "No differences found" | 7 | 5 |
| No comparison was made | 4 | 8 |
| Ran out of time without finding anything | 3 | 1 |

**The one fix.** cronsim `81f4e4f97`: `format_time(1, 0)` went from `'1:00'` to `'01:00'`. Almost showed exactly that.

**It rarely looked.** It checked an edited function or method directly in 8 of the 73 commits: 4 loud and 4 quiet. In the first test it was 16 of 73, on libraries chosen
because they suit it. This is the main reason for the result.

**The false alarm bar was met mostly by not looking.** Only 4 of the 33 quiet commits had an edited function checked.

**When it spoke, it was usually wrong.** It spoke about 5 commits, and 4 of those reports were false:

- yamllint, three loud commits: two functions "give different answers". They return module objects, and the printed form of a module contains the folder it was loaded from.
  Nothing had changed. These are not counted as false alarms, because the rule counts those on quiet commits only.
- instructor `a93763510`, quiet: a function "can no longer be checked" because it leaves a thread running. The commit did not touch it, and the same
  claim did not appear in the `--json` run of the same commit.

**12 commits were not compared at all.** Almost refused to import aioice, lightning and django. The first two look for a C library while importing, and
django's development version asks git for its date. Almost blocks starting other programs. The four loud ones among them would have brought the
total to 5 at most, if every one had been reported.

This was not caused by the test's sandbox. All three packages import inside it when Almost is not involved, and Almost refuses a one-function package that calls
`ctypes.util.find_library("c")` outside the sandbox too.

## How it was run

- Once, on 30 December 2026, from 06:10 to 06:38, with 2 commits at a time on 6 cores. The load was 0.9 at the start, and a check two minutes in showed nothing else heavy running.
- No commit was rerun, and the harness did not fail on any.
- `list.json` and `exam.py` match the hashes in `../EXAM.md`.
- Each commit was run twice in a row, for the printed text and for `--json`. Labels use the printed text. The JSON was used only to count which edited functions were checked, and to see whether the false alarm repeated.

**A mistake by the examiner.** Before the freeze, `exam.py` was changed to answer a question about generated version files. The examiner then said that the sealed copy was back
in place, and it was not. This was found by comparing hashes before the run, and the sealed copy was restored. The changed copy was never used on the list. It is published as `variant.py`.

## Doubts

- One person wrote the labels. For silent commits there is nothing to judge: `LABELS.md` repeats what Almost printed.
- The machine has fewer cores than the one Almost was tuned on. Only four commits ran out of time, three of them loud. In those three, no edited function had been checked, although the
  edited ones are tried first. Even if all three had been reported, the result would be 4. Only by also counting
  all four commits that were not compared could the total pass 5, and both limits are Almost's own.
- The rule requires a proving test that runs without a network, so the list leans towards libraries that are easy to test.
- 40 commits is a small sample. If Almost really reported 5 in 40, one or fewer would come up about 3 times in 100.

## Files

- `LABELS.md`: every commit, with its label and the reason.
- `outputs.json`: what Almost printed for each commit.
- `results-with-json.json.xz`: the same with the `--json` output, compressed.
- `list.json`, `exam.py`: the sealed files. `variant.py`: see above.

In both output files, the name of the home directory was replaced with `user`. Nothing else was changed.

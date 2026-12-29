# Field notes: 20 libraries

Does `almost find` turn up real surprises in popular Python libraries, or only trivia?
Everything in "The protocol" was committed before any of these libraries was surveyed.

## The protocol

### The bar

`find` stops being the headline unless both are true:

1. at least 5 of the 20 libraries have a surprise;
2. at least 1 in 10 of the graded findings is worth reading.

### The instrument

- Almost at commit `5304ee2`, unchanged. 1000 tries, seed 0, 10 seconds of patience, Python 3.12 on Linux.
- [`field_notes.py`](field_notes.py) asks the same questions as `almost find`, but can run out of time.
  The budget is **10 minutes per library**. Laws about one function come first, then pairs in an order
  shuffled with a fixed seed. If the time runs out, the notes say how many questions were asked.
  Checked beforehand on `base64`, `textwrap` and `quopri`: the laws are identical to `almost find`.
- At most 2 libraries at a time. No library is run twice to get a better result. If a run fails for a reason
  that has nothing to do with the library, it is repeated and the notes say so.

### The libraries

The newest release of each that was published before 2026-12-16 and has a wheel, so that nothing is less
than two weeks old. All 28 packages, dependencies included, are pinned in
[`field-notes-pins.txt`](field-notes-pins.txt). The rank is by downloads over 30 days, from
[top-pypi-packages](https://hugovk.github.io/top-pypi-packages/) of 2026-12-01.

| Popular, whether or not they suit the tool | rank | Chosen because they suit it | rank |
|---|---|---|---|
| boto3 1.45.1 | 1 | wcwidth 0.9.6 | 119 |
| idna 3.22 | 5 | sqlparse 0.6.1 | 261 |
| urllib3 2.8.1 | 6 | python-slugify 9.2.1 | 356 |
| charset-normalizer 3.5.3 | 7 | humanize 4.17.0 | 463 |
| requests 2.34.2 | 8 | webcolors 25.10.0 | 478 |
| pyyaml 6.0.5 | 10 | inflection 0.6.1 | 544 |
| python-dateutil 4.0.0 | 13 | boltons 26.2.0 | 677 |
| click 8.5.1 | 19 | ftfy 6.3.1 | 887 |
| markupsafe 3.0.4 | 30 | natsort 8.4.0 | 929 |
| werkzeug 3.1.9 | 137 | w3lib 2.6.0 | 1455 |

The second group was picked in our favour, so the two are always reported apart. `packaging` (rank 2) was
on the first list and was removed: an early version of Almost was run on it, and a false alarm there
led to a fix. The highest-ranked library not already listed, `boto3`, took its place.

### What counts as one finding

- Only laws with the status "almost" (they fail on at most 20% of the inputs that could test them).
- Laws with the same shape, kind, failure counts and smallest counterexample are one finding, seen through several functions.
- If a library has more than 15 findings, a random 15 are graded: `random.Random(f"field notes {module}").sample(...)`
  over the findings sorted by statement. A surprise noticed outside the sample is mentioned but not counted.
- Counted but not graded: laws that fail on 20% to 50% of inputs, and functions that crash or modify their argument on
  more than 20%.

### Grading

In this order, for each finding: read the function's source, reproduce the failure in plain Python, write down the verdict,
then read the documentation, and last of all the issue tracker. A verdict may move from "surprise" to "documented",
with the quote that moved it. It never moves to "surprise".

- **Surprise**, only if all four are true:
  1. *Reliance*: a sensible caller could write code that depends on the law.
  2. *Reach*: the function is public, meaning documented or exported by the package for others to use.
  3. *Realistic*: an input that breaks it could turn up in ordinary use of that function. If the counterexample is
     gibberish, there must be a realistic input that fails for the same reason.
  4. *Undocumented*: the docs, docstring, comments and tests of that version do not say that it happens.
- **Documented**: the first three are true, but it is written down. The line is quoted.
- **Noise**: anything else. The reason is one of *wrong input* (not what the function is for), *not a law* (nobody would
  expect it), *internal* (not for callers), or *artefact* (caused by how Almost generates or compares).

"Worth reading" means surprise or documented. The share of surprises alone is reported too.
Whether a surprise is already in the issue tracker is recorded and does not change the verdict.
If in doubt between two verdicts, the less flattering one wins.

A second reader grades the same findings without seeing these verdicts, and the disagreements are published.
Anything that may be a security problem is left out of this file and reported privately. The notes say how many were left out.

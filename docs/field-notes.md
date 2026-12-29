# Field notes: 20 libraries

**The bar was not met: 1 of 20 libraries had a surprise, and it needed 5.** By the rule set beforehand,
`almost find` should not be the headline.

This is what was there when Almost was pointed at 20 Python libraries it had never seen. The protocol at the end of this file
was committed before any of them was surveyed (`37ecec6`) and has not been changed since.

## Result

| | needed | found |
|---|---|---|
| libraries with a surprise | 5 of 20 | **1 of 20** |
| graded findings worth reading (surprise or documented) | 1 in 10 | **14 of 111** (1 in 8) |
| surprises alone | | 4 of 111 |

The second half of the bar is met, but not by much. Those 14 findings are 9 separate facts, because one fact often shows up
in several laws.

| | functions | judged | laws held | almost-laws | findings | graded | surprise | documented | fail 20-50% |
|---|---|---|---|---|---|---|---|---|---|
| **Popular** | | | | | | | | | |
| boto3 | 64 | 11 | 31 | 0 | 0 | 0 | | | 0 |
| idna | 21 | 8 | 23 | 14 | 14 | 14 | | 5 | 10 |
| urllib3 | 43 | 11 | 19 | 1 | 1 | 1 | | | 1 |
| charset-normalizer | 39 | 11 | 14 | 4 | 4 | 4 | | | 0 |
| requests | 64 | 17 | 43 | 9 | 9 | 9 | | | 3 |
| pyyaml | 26 | 7 | 75 | 2 | 2 | 2 | | | 1 |
| python-dateutil | 15 | 1 | 3 | 1 | 1 | 1 | | | 0 |
| click | 56 | 11 | 39 | 8 | 7 | 7 | | | 0 |
| markupsafe | 3 | 3 | 60 | 0 | 0 | 0 | | | 0 |
| werkzeug | 90 | 27 | 73 | 23 | 23 | 15 | | | 9 |
| **Chosen because they suit it** | | | | | | | | | |
| wcwidth | 33 | 12 | 24 | 4 | 4 | 4 | | 4 | 5 |
| sqlparse | 43 | 6 | 17 | 5 | 5 | 5 | | | 1 |
| python-slugify | 3 | 2 | 9 | 0 | 0 | 0 | | | 3 |
| humanize | 24 | 8 | 15 | 1 | 1 | 1 | | | 0 |
| webcolors | 19 | 1 | 5 | 0 | 0 | 0 | | | 0 |
| inflection | 12 | 12 | 25 | 12 | 12 | 12 | 4 | | 3 |
| boltons | 172 | 95 | 589 | 59 | 42 | 15 | | | 73 |
| ftfy | 40 | 27 | 31 | 0 | 0 | 0 | | | 0 |
| natsort | 37 | 16 | 132 | 9 | 8 | 8 | | 1 | 11 |
| w3lib | 39 | 25 | 101 | 41 | 35 | 15 | | | 20 |
| **Total** | **843** | **311** | **1328** | **193** | **168** | **113** | **4** | **10** | **140** |

113 findings were drawn, and 2 of them are left out of every verdict here because they might bear on security. They were reported
privately. Even if both were surprises, the bar would still be missed.

The popular group had no surprises at all in 53 graded findings, and 5 documented ones, all in `idna`.
The group picked in our favour had 4 surprises and 5 documented in 58.

## The surprises

All four are in `inflection` 0.6.1, in plain Python:

```python
>>> from inflection import *
>>> humanize('CAFÉ')                        # humanize('CAFE') is 'Cafe'
'CafÉ'
>>> titleize('3D Model')                    # which is what titleize('3d model') returns
'3 D Model'
>>> camelize('user__name')                  # and camelize('User_name') is 'UserName'
'User_name'
>>> singularize(pluralize('CATEGORY'))      # the docstring calls one the reverse of the other
'CATEGORy'
```

| law | failed | on the tracker |
|---|---|---|
| `humanize(x.upper()) == humanize(x.lower())` | 34 of 435 | pull request #101, open |
| `titleize(titleize(x)) == titleize(x)` | 71 of 613 | not this one; #61, closed, is about "2ND" |
| `camelize(camelize(x)) == camelize(x)` | 2 of 243 | issue #26, open |
| `singularize(pluralize(x)) == x` | 29 of 999 | nothing found for capitals |

Two of the four had already been found by people using the library.

## The documented ones

| library | what happens | findings | where it says so |
|---|---|---|---|
| idna | `decode(encode('Example'))` is `'example'` | 3 | a test: "ulabel() lowercases ASCII labels while alabel() preserves case" |
| idna | `decode('EXAMPLE')` works, `decode('É')` raises | 2 | README: "not a permissible label as capital letters are not allowed" |
| wcwidth | `wcwidth('\t')` is -1, `width('\t')` is 8 | 2 | docs: "Note that `-1` is returned for control codes" |
| wcwidth | `rjust('a\tb', 12)` is 9 cells wide, not 12 | 2 | docstring: "moves any tabs to a later stop and produces an incorrect alignment result" |
| natsort | `os_sorted(['src', 'src/'])` depends on the order it was given | 1 | `ns.PRESORT`: without it, the order "would depend on the order they appeared in the input" |

These are real traps, but the authors knew about them first.

## The noise: 97 of 111

| reason | findings | for example |
|---|---|---|
| not a law anyone would expect | 68 | `parse_csp_header(hash_pin(parse_csp_header(x))) == parse_csp_header(x)` |
| internal function | 14 | `charset_normalizer.utils.is_unprintable` |
| wrong input | 12 | `easter(2.675)` |
| caused by Almost itself | 3 | feeding a parsed list back to a function that parses text |

The largest source is pairing unrelated functions, then asking whether a function can be applied to the two halves of a text.

## What it could not see

Only 311 of 843 functions were judged. Of the rest, 17 misbehaved and 515 gave a reason:

| reason | functions |
|---|---|
| wants a type Almost cannot make | 106 |
| rejects nearly everything it is fed | 97 |
| has no required arguments | 94 |
| gives the same answer to everything | 83 |
| its answers cannot be compared, or change | 70 |
| needs three or more arguments | 49 |
| its signature cannot be read, or no law got enough evidence | 16 |

In `boto3`, `python-dateutil` and `webcolors` hardly anything could be judged, so finding nothing there says nothing about
them. Most of what these libraries offer is in classes, which are not counted here at all.

## Mistakes

**Mine.** I wrote "noise" next to `remove_tags(x) == replace_tags(x)` in `w3lib` before reading its source, which breaks
the order the protocol sets. The source says `replace_tags` "just removes all tags" by default, so a caller could expect them to agree:

```python
>>> from w3lib.html import remove_tags, replace_tags
>>> remove_tags('press <3> now'), replace_tags('press <3> now')
('press  now', 'press <3> now')
```

That looks like a surprise. The protocol says a verdict never moves *to* surprise, so it is not counted. It would have made 2 of 20.
I found it by going back to read every source I had skipped.

**The tool's.**

- **Functions that change global state spoil later answers.** Almost called `yaml.add_constructor` and its neighbours with random input,
  after which `safe_load(dump(safe_load('a:')))` seemed to fail. In plain Python it holds. It was the only one of the 113 that did
  not reproduce there. A law that held, or was never reported, could have been spoiled in the same way without anyone noticing.
- **It has no words.** `singularize(pluralize('wave'))` is `'wafe'`, and 32 of 222 everyday words I tried do not come back.
  Almost judged that law on 999 inputs and never met one of them. It found the law through `'\n'` and `'xY'`.
  The issue tracker had it already (#89).

## The 20% line

140 laws fail on 20% to 50% of the inputs that can test them, against 193 below the line. More than half are in `boltons`.
They were counted and not graded, so this says how many there are and not whether any are worth reading.

## The second reader

A second reader graded the same 111 findings from a numbered list, having seen only the grading rules. **By their labels, 2 of 20
libraries had a surprise (`inflection` and `w3lib`), so the bar is missed either way.** They found 19 of 111 worth reading,
against 14 in the first reading.

The two agree on 96: 2 surprises, 7 documented and 87 noise. They disagree on 15:

| number | law | first reader | second reader |
|---|---|---|---|
| 48 | inflection: `camelize(camelize(x)) == camelize(x)` | surprise | noise |
| 51 | inflection: `humanize(x.upper()) == humanize(x.lower())` | surprise | noise |
| 85 | w3lib: `remove_tags(x) == replace_tags(x)` | noise | surprise |
| 56 | natsort: `os_sorted(x) == os_sorted(reversed x)` | documented | noise |
| 91 | wcwidth: `center(center(a, b), b) == center(a, b)` | documented | noise |
| 93 | wcwidth: `rjust(rjust(a, b), b) == rjust(a, b)` | documented | noise |
| 29 | idna: `decode(alabel(x)) == x` | noise | documented |
| 34 | idna: `decode(ToASCII(x)) == x` | noise | documented |
| 37 | idna: `ToUnicode(encode(x)) == x` | noise | documented |
| 40 | idna: `ToUnicode(alabel(x)) == x` | noise | documented |
| 58 | natsort: `humansorted(x) == natsorted(x)` | noise | documented |
| 59 | natsort: `index_humansorted(x) == index_natsorted(x)` | noise | documented |
| 60 | natsort: `natsorted(x) == realsorted(x)` | noise | documented |
| 61 | natsort: `index_natsorted(x) == index_realsorted(x)` | noise | documented |
| 62 | natsort: `index_humansorted(x) == index_realsorted(x)` | noise | documented |

The second reader's caveats:

- They checked the plausible findings in plain Python and read the source of `titleize`, `singularize`, `remove_tags` and
  `replace_tags`. For the rest they relied on the counterexample and what they knew of the library, so their "noise" labels weigh less.
- Their "documented" labels are from memory of the docs, without a quoted line. That is a weaker standard than the protocol asks for.
- After seeing `humanize('CAFÉ')` they think the first reader is right about 51. No label was changed on either side.

Number 85 is the verdict described under "Mistakes". The second reader called it a surprise without knowing about that. Their
example was `remove_tags('1<2 and 3>2')`, which gives `'12'`.

## What this does and does not show

- Two readers' judgement of 111 findings, and they disagreed on 15.
- 55 findings outside the samples were not graded, in `boltons`, `w3lib` and `werkzeug`.
- "Undocumented" means I did not find it in the docs, docstrings and tests of that version.
- It tests `find` on libraries that thousands of people have already used. It says nothing about `diff`, where a dull law becomes
  interesting because a change broke it.
- All 20 surveys asked every question they had, in 16 minutes of computing. None ran out of time and none was repeated.

---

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

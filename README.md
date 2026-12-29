# Almost

Almost finds the laws your Python code obeys, and the ones it *almost* obeys.

A law is a rule nobody wrote down. The order of items in a cart doesn't change the
total. Saving a file and opening it again gives you the same file. Almost guesses
rules like these, runs your functions on about a thousand inputs, and keeps what survives.

The laws that nearly survive are the interesting ones. Here is Almost on Python's own
`base64` module, with no hints:

```
$ almost find base64
Almost laws (look here first): 3

  b64decode(urlsafe_b64encode(x)) == x    [bytes]
    failed 151 of 853, smallest: b'\xff'
```

Encode with the URL-safe alphabet, decode with the ordinary one, and you usually get
your data back. Usually. That mix-up is a real and well-known bug, and it hides from
tests because most inputs work.

## Try it

```
uv tool install git+https://github.com/devchaudhary24k/almost
almost find textwrap
almost find yourpackage --path src
```

Python 3.10 or later, on Linux or macOS. No dependencies.

Almost needs to import your package, so run it with a Python that can.

## Where this is going

The goal is a law diff on every pull request. A normal diff shows which lines changed.
A law diff shows which promises changed. This one is
a cart total after someone adds "10% off the first item":

```
total(x) == total(reversed x)
  before: held 568 times
  after:  failed 19 of 30, smallest: [0, 10]
```

Comparing two surveys works today (`almost_laws.diff`). Doing it from git, and hiding
the laws that are true but boring, is what comes next.

## What it does not do

- **It never proves anything.** "Held 1000 times" means it tried 1000 times and could not break it.
- **It is not a sandbox.** Almost calls your functions with random arguments. It refuses file
  writes, subprocesses and network connections, and drops any function that tries. That stops
  accidents, not malicious code. Do not point it at code you would not run.
- **It only sees plain functions** that take one or two simple arguments: numbers, strings, bytes,
  dates, and lists or dicts of those.

## Standing on

- [QuickSpec](https://github.com/nick8325/quickspec) discovers equational laws in Haskell.
- [Daikon](https://plse.cs.washington.edu/daikon/) infers invariants from running programs.
- [Hypothesis](https://hypothesis.readthedocs.io/en/latest/ghostwriter.html) can write tests for laws you already suspect.
- [CrossHair](https://crosshair.readthedocs.io/en/latest/diff_behavior.html) finds inputs where two versions of a function differ.

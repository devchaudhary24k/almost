# Almost

A normal diff shows which lines changed. Almost shows which promises changed.

Here is a pull request that adds one harmless-looking `abs()` to a decoder:

```
$ almost diff codec --base main
1 promise broke. Is this intended?

codec.encode and codec.decode: the round trip no longer gives back the original

                 before  after
  encode(-1)     'n-1'   'n-1'
  decode('n-1')  -1      1

  Before: held on all 1000 inputs that could test it.
  After:  fails on 361 of the same 1000.

This is evidence, not proof.
```

Nobody wrote a test for that round trip, or told Almost that the two functions belong
together. It noticed that they undo each other, and then that they stopped.

## Does it work?

Not well enough yet. When code it can call is broken on purpose, it notices 92 times out of 99.
Then it was run on 73 real commits from five libraries, chosen by a rule written beforehand.
**It found none of the bug fixes among them.** It raised no false alarm either, but mostly because it had not looked:
three out of four real commits changed classes, private code or functions it cannot call.

The [full results](bench/RESULTS.md) say why, commit by commit. The next version will be tested once more, on new
libraries. If it does not report at least 5 of 40 real fixes, with at most 2 false alarms in 33 quiet commits,
this page will say that the idea did not work.

## Use it

```
uv tool install git+https://github.com/devchaudhary24k/almost

almost diff yourpackage                # what changed since this branch left origin's default branch
almost diff yourpackage --base v1.2    # or since any other commit
```

It uses the active virtual environment, or `.venv`, to import your package. It looks in `src`
if there is one. `--python` and `--path` override both.

On every pull request:

```yaml
- uses: actions/checkout@v7
  with:
    fetch-depth: 0
# install your package's dependencies here
- uses: devchaudhary24k/almost@main
  with:
    module: yourpackage
```

The report goes to the job log and summary. It never fails the build because a promise
broke, since many are broken on purpose. It fails only when it could not compare at all.

Python 3.10 or later, on Linux or macOS. No dependencies.

## How it works

1. **Find out what each function accepts**, from its type hints, or by trying things.
2. **Ask both versions the same questions**, about a thousand each, and compare the answers.
3. **Test laws on both**: does order matter, does doing it twice change anything, do these two
   functions undo each other? A law that held before and fails now is a broken promise.
4. **Shrink** each failure to the smallest example it can find, and show real values.

Comparing answers catches more. Laws explain better, and they reach inputs that random testing
does not: random text is rarely a valid message for `decode`, but the output of `encode` always is.

## Exploring

`almost find` lists the laws one version obeys, and the ones it *almost* obeys. With no hints, it reports that Python's
`b64decode(urlsafe_b64encode(x)) == x` fails for `b'\xff'` and about one input in six, which is a real and well-known trap.

Finds like that are rare. Pointed at [20 popular libraries](docs/field-notes.md), it turned up real surprises in only one
or two, depending on who judged. In one of them, `singularize(pluralize('wave'))` is `'wafe'`.

## What it does not do

- **It never proves anything.** "No differences found" means it asked and heard none.
- **It checks plain functions only**, with one or two simple arguments: numbers, strings, bytes,
  dates, and lists or dicts of those. A class counts when its constructor and one method need at most two of those between them. It always lists what it did not check.
- **It is not a sandbox.** Almost calls your functions with random arguments. It refuses file
  writes, subprocesses and network connections, and drops any function that tries. C extensions
  can get around that, and nothing stops a function from reading files. Do not point it at code
  you would not run.
- **It compares code, not environments.** If your dependencies changed too, both versions still run
  with the same packages, unless you pass `--before-python`.

## Standing on

- [QuickSpec](https://github.com/nick8325/quickspec) discovers equational laws in Haskell.
- [Daikon](https://plse.cs.washington.edu/daikon/) infers invariants from running programs.
- [Hypothesis](https://hypothesis.readthedocs.io/en/latest/ghostwriter.html) can write tests for laws you already suspect.
- [CrossHair](https://crosshair.readthedocs.io/en/latest/diff_behavior.html) finds inputs where two versions of a function differ.

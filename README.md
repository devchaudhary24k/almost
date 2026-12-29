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

`almost find` lists the laws one version obeys, and the ones it *almost* obeys. On Python's own
`base64`, with no hints:

```
$ almost find base64
Look here first: 1

  b64decode(urlsafe_b64encode(x)) == x    [bytes]
    failed 151 of 853, smallest: b'\xff'
    same with decodebytes, standard_b64decode
```

Encode with the URL-safe alphabet, decode with the ordinary one, and you usually get your
data back. Usually. That is a real and well-known trap.

Not every near miss is a bug. Many only say that the rule was never meant to hold.

## What it does not do

- **It never proves anything.** "No differences found" means it asked and heard none.
- **It checks plain functions only**, with one or two simple arguments: numbers, strings, bytes,
  dates, and lists or dicts of those. No classes. It always lists what it did not check.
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

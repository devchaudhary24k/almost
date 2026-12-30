# Almost

A normal diff shows which lines changed. Almost was meant to show which promises changed.

**This was an experiment, and it is over. The idea did not work well enough to be useful.** In the final test, on libraries it had
never seen, Almost reported 1 of 40 real bug fixes. The bar, set before the test, was 5. Please don't rely on it.
The code stays here with every result, for anyone who wants to try something similar.

## The idea

Here is a pull request that adds one harmless-looking `abs()` to a decoder:

```
$ almost diff codec --base main
1 promise broke. Is this intended?

codec.encode and codec.decode: the round trip no longer gives back the original

                 before  after
  encode(-1)     'n-1'   'n-1'
  decode('n-1')  -1      1

  Before: held on all 1000 inputs that could test it.
  After:  fails on 505 of the same 1000.

This is evidence, not proof.
```

Nobody wrote a test for that round trip, or told Almost that the two functions belong
together. It noticed that they undo each other, and then that they stopped.

## Does it work?

No. This is how it did in the final test, on 73 real commits from 27 libraries drawn at random. The [rule](bench/EXAM.md) was published first,
and the list was kept secret until the test was over.

| | Bar | Result |
|---|---|---|
| Real fixes reported | at least 5 of 40 | **1 of 40** |
| False alarms on commits that should change nothing | at most 2 of 33 | 1 of 33 |

- **It rarely got to look.** It checked an edited function directly in only 8 of the 73 commits. That is also why there was only one false alarm.
- **When it spoke, it was usually wrong.** It spoke about 5 commits, and 4 of those reports were false. Three were on
  commits that contained a fix, where the rule does not count false alarms.
- **The test before it went no better.** On the [first 73 commits](bench/RESULTS.md) it found none of the 40 fixes. It was then improved on those
  same commits until it noticed 16 of them in our own rehearsal. Almost none of that carried over to new code.

The [full result](bench/exam/README.md) has a label and a reason for every commit.

### What we learned

- **Reaching the code is the hard part, not judging it.** Guessed inputs work for small functions that take numbers and text. Most real fixes
  sit behind objects, connections and configuration, which guessing rarely reaches.
- **Breaking code on purpose is a poor test.** An earlier version noticed 92 of 99 bugs that we planted in functions it could call. That said nothing about real commits.
- **Practice results mislead.** 16 of 40 on the commits it was built on became 1 of 40 on new ones. Without a secret list, this page would have made a very different claim.

## Try it

```
uv tool install git+https://github.com/devchaudhary24k/almost

almost diff yourpackage                # what changed since this branch left origin's default branch
almost diff yourpackage --base v1.2    # or since any other commit
```

It uses the active virtual environment, or `.venv`, to import your package. It looks in `src`
if there is one. `--python` and `--path` override both.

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

## What it cannot see

Silence never means that a change is safe. It misses bugs in:

- **Functions that need something special:** an open file, a callback, an object of your own class, a required keyword argument, or more than three required arguments.
- **Text with a strict format.** Random text is almost never a valid date or address. Almost borrows examples from your tests. Without any, it mostly sees the function refuse its input.
- **Rare inputs.** It tries about a thousand of each kind. If a bug needs one exact value, finding it is luck.
- **The outside world:** files, network, other programs, the clock, threads and chance.
- **Steps in a certain order.** It makes an object and calls one method. A bug that needs three calls in a row stays hidden.
- **Error messages.** It compares the type of an exception, not its text.

It also cannot tell a fix from a mistake. It shows what changed, and you decide whether you meant it.

## Known faults

The final test found these. They are not fixed, so that the code here is the code that was tested.

- A function that returns a module is reported as changed when nothing changed, because a module prints the folder it was loaded from.
- A package that opens a file for writing or starts another program while it is imported cannot be compared at all. `ctypes.util.find_library` is enough to cause this.
- A function that has nothing to do with the change can be blamed for leaving a thread running.

And two that are there by design:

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

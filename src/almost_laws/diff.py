"""Ask two versions of a module the same questions. Which answers and which laws changed?

Whatever we are about to report is asked once more in fresh processes. An answer that depends on the
time, on memory addresses or on what was asked before does not survive that, and is not reported.

The result is plain JSON. `screen.render` turns it into text for a person.

    verdict     "broken"         a law failed, or a function was lost
                "changed"        some answers differ, or a law can be tested on fewer inputs
                "same"           no difference found
                "unchecked"      no difference found, but we did not look at what was edited, or ran out of time
                "no comparison"  one side could not be set up; `reason` says why
    functions   one entry for every public function on either side, by name. `outcome` is
                "same", "changed", "lost" (no longer testable), "gone", "new", "unchecked"
                or "laws only" (compared only through laws it shares with another function)
                Laws are only asked about when the change could have affected one of the functions.
    broken      laws that held, or nearly held, and now fail on inputs where they did not fail
    quiet       such laws that now say nothing where they used to hold, because a function became too slow
    unreached   how many functions we had no time for
    unasked     how many laws we had no time for
    edited      pieces of code that the change edited, private ones too, and whether any of our inputs ran them
    modules     modules that could not be imported, with the reason on each side
"""

import sys
import time
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from almost_laws import guard
from almost_laws.answers import alike, spell
from almost_laws.edits import edited
from almost_laws.examples import gather
from almost_laws.survey import ImportFailed, Lost, Session, SurveyError, laws
from almost_laws.values import cases, merge, shrink
from almost_laws.worker import status

LIMIT = 150  # seconds to look for differences. Making sure of what we found comes on top
SHRINKING = 5  # seconds to make one example easier to read
UNAFFECTED = 100  # questions for a function that the change should not be able to reach


OUT_OF_TIME = "we ran out of time"


@dataclass(frozen=True)
class Side:
    path: Sequence[str | Path] = ()
    python: str = sys.executable


def compare(
    module: str,
    before: Side,
    after: Side,
    tries: int = 1000,
    seed: int = 0,
    patience: float = 10,
    examples: Iterable[str | Path] = (),
    limit: float = LIMIT,
) -> dict:
    deadline = time.monotonic() + limit
    result = {
        "module": module, "tries": tries, "verdict": "no comparison", "reason": None,
        "functions": {}, "broken": [], "quiet": [], "edited": {}, "modules": {}, "unreached": 0, "unasked": 0,
    }  # fmt: skip
    try:
        with TemporaryDirectory() as here, Session(module, before.path, before.python, patience, here, True) as old:
            try:
                with Session(module, after.path, after.python, patience, here, True) as new:
                    if old.questions != new.questions:
                        raise SurveyError("the two Pythons would be asked different questions")
                    _Comparison(result, old, new, tries, seed, gather(examples), deadline).run()
            except ImportFailed as error:
                result |= {"verdict": "broken", "reason": str(error)}
    except SurveyError as error:
        result |= {"reason": str(error)}
    return result


def _helper() -> ThreadPoolExecutor:
    return ThreadPoolExecutor(1, initializer=guard.trust_this_thread)


def _tally(marks: str) -> dict[str, int]:
    return {"told": len(marks) - marks.count("."), "broke": marks.count("-")}


def _promised(marks: str) -> bool:
    """Was this ever a promise? If not, there is nothing to break."""
    return status(**_tally(marks)) in ("held", "almost")


class _Comparison:
    def __init__(self, result, old: Session, new: Session, tries: int, seed: int, examples: dict[str, list], deadline: float):
        self.deadline = deadline
        self.result, self.old, self.new, self.tries, self.seed = result, old, new, tries, seed
        self.functions = result["functions"]
        self.examples = examples
        self.constants: dict[str, tuple] = {}  # from either version, so that both are asked about them
        self.halfway: float | None = None
        self.flat: dict[str, list] = {}  # inputs that a function answers all alike: worth comparing, but proves little
        self.last_question: dict[str, dict] = {}  # what lost us a function on the "after" side
        self.example: dict[str, tuple] = {}
        self.dropped: dict[str, dict[str, str]] = {}  # name: {"before" and/or "after": reason}

    def run(self) -> None:
        self.modules()
        names, self.reach = edited(self.old.files(), self.new.files())
        if self.old.python != self.new.python:
            self.reach = None  # what the package stands on may have changed as well
        module = self.result["module"]
        self.result["edited"] = {n: False for n in names if n == module or n.startswith(f"{module}.")}
        shared = sorted(self.pair_up(), key=self.urgency)
        signatures: dict[str, list] = {}
        for name in shared:
            # What the change cannot reach may use half of the time that is left when its turn comes.
            if self.urgency(name) == 3 and not self.halfway:
                self.halfway = (time.monotonic() + self.deadline) / 2
            if time.monotonic() > (self.halfway or self.deadline):
                self.functions[name]["reason"] = OUT_OF_TIME
                self.result["unreached"] += 1
                continue
            accepted = self.audition(name)
            if name in self.dropped:
                continue
            signatures[name] = accepted
            if accepted or self.affected(name):
                self.compare_answers(name, accepted or self.flat[name])
        plain = {name: kinds for name, kinds in signatures.items() if not self.old.functions[name]["shown"]}
        questions = [law for law in laws(plain) if any(map(self.affected, law[1]))]
        questions.sort(key=lambda law: min(map(self.urgency, law[1])))
        for law, old, new in self.look_ahead(questions):
            if OUT_OF_TIME not in (old, new) and self.dropped.keys().isdisjoint(law[1]):
                self.compare_law(*law, old, new)
        self.confirm()
        self.settle(shared)

    def ask(self, side: str, do: str, names: list[str], **request) -> dict:
        try:
            return (self.old if side == "before" else self.new).ask(do, names, **request)
        except Lost as lost:
            self.lose(lost, side, {"do": do, "names": names, **request})
            raise

    def lose(self, lost: Lost, side: str, question: dict) -> None:
        self.dropped.setdefault(lost.name, {})[side] = lost.reason
        if side == "after":
            self.last_question[lost.name] = question

    def ask_both(self, do: str, names: list[str], **request) -> list[dict | None]:
        """Ask both sides at the same time. None: that side lost the function."""

        def ask(side):
            try:
                return self.ask(side, do, names, **request)
            except Lost:
                return None

        with _helper() as other:
            new = other.submit(ask, "after")
            return [ask("before"), new.result()]

    def look_ahead(self, questions: list[tuple]) -> list[tuple]:
        """Return (law, old marks, new marks), with each side working through the laws at its own pace.

        This changes nothing but the time it takes. What is found here counts only once `compare_law`
        reaches it, in order. Marks are None when there seemed to be no need to ask, and Lost when a
        function was lost.
        """
        lost_already = set(self.dropped)

        def marks(session: Session, law: tuple, before: Future | None = None) -> str | Lost | None:
            old = before and before.result()
            if old == OUT_OF_TIME:
                return OUT_OF_TIME
            if before and not (isinstance(old, str) and _promised(old)):
                return None
            if not lost_already.isdisjoint(law[1]):
                return None
            if time.monotonic() > self.deadline:
                self.result["unasked"] += 1
                return OUT_OF_TIME
            try:
                return session.ask("verdicts", law[1], stop=not before, **self.about(*law))["marks"]
            except Lost as lost:
                lost_already.add(lost.name)
                return lost

        sides = _helper(), _helper()
        try:
            answers = []
            for law in questions:
                old = sides[0].submit(marks, self.old, law)
                answers.append((law, old, sides[1].submit(marks, self.new, law, old)))
            return [(law, old.result(), new.result()) for law, old, new in answers]
        finally:
            for side in sides:
                side.shutdown(cancel_futures=True)

    def about(self, shape: str, names: list[str], kinds: tuple[str, ...]) -> dict:
        constants = merge(*(self.constants[name] for name in names))
        return {"shape": shape, "kinds": kinds, "tries": self.tries, "seed": self.seed, "constants": constants}

    def marks(self, side: str, law: tuple, early: str | Lost | None) -> str:
        """What `look_ahead` found, or the answer now if it did not ask."""
        if isinstance(early, Lost):
            self.lose(early, side, {"do": "verdicts", "names": law[1], "stop": side == "before", **self.about(*law)})
            raise early
        return early or self.ask(side, "verdicts", law[1], stop=side == "before", **self.about(*law))["marks"]

    def modules(self) -> None:
        for name in self.old.failed | self.new.failed:
            known = name in self.old.loaded
            self.result["modules"][name] = {
                "before": self.old.failed.get(name),
                "after": self.new.failed.get(name),
                "lost": known and name in self.new.failed,
            }

    def pair_up(self) -> list[str]:
        """Match functions by any public name they share, so that adding a re-export hides nothing."""
        old, new = self.old.functions, self.new.functions
        shared: dict[tuple, str] = {}
        for first in dict.fromkeys(about["first"] for about in old.values()):
            aliases = [name for name, about in old.items() if about["first"] == first]
            kept = [name for name in aliases if name in new]
            for name in kept:
                shared.setdefault((first, new[name]["first"]), name)
            for name in aliases:
                if name in new or not old[name]["home"]:
                    continue  # still here, or an import nobody promised to keep
                module = old[name]["module"]
                if (
                    old[name]["shown"]
                    and (owner := name.rpartition(".")[0]) not in self.new.others
                    and module not in self.new.failed
                ):
                    self.functions[owner] = {"outcome": "gone", "edited": True, "reason": None}
                    continue  # say once that the class is gone, not once for each method
                if module in self.new.failed:
                    self.functions[name] = {"outcome": "lost", "edited": True, "reason": f"{module} no longer imports"}
                elif name in self.new.others:
                    reason = "still there, but no longer something we can call"
                    self.functions[name] = {"outcome": "unchecked", "edited": True, "reason": reason}
                else:
                    reason = f"still there as {kept[0]}" if kept else None
                    self.functions[name] = {"outcome": "gone", "edited": True, "reason": reason}
        paired = {first for _, first in shared}
        for name, about in new.items():
            if about["first"] == name and name not in paired:
                self.functions[name] = {"outcome": "new", "edited": True, "reason": None}
        for name in shared.values():
            names = {name, old[name]["defined"], new[name]["defined"]}
            self.functions[name] = {
                "outcome": "unchecked", "edited": not names.isdisjoint(self.result["edited"]), "reason": None,
                "inputs": 0, "differ": 0, "unclear": 0, "raised": 0, "laws": 0, "example": None,
            }  # fmt: skip
            if old[name]["shown"] != new[name]["shown"]:
                # One argument that became optional, and we would no longer be giving both sides the same thing.
                self.functions[name]["reason"] = "takes other arguments than before"
        return [name for name in shared.values() if old[name]["shown"] == new[name]["shown"]]

    def urgency(self, name: str) -> int:
        """Lowest first: edited, reached by the edit, in an edited module, anything else."""
        if self.functions[name]["edited"]:
            return 0
        if self.affected(name):
            return 1
        module = f"{self.old.functions[name]['module']}."
        return 2 if any(f"{piece}.".startswith(module) for piece in self.result["edited"]) else 3

    def audition(self, name: str) -> list:
        """Every kind of input that either version accepts. A guess that differs must not hide a function."""
        found, flat, reason = [], [], None
        for reply in self.ask_both("audition", [name], examples=self.examples_for(name)):
            if reply is None:
                continue
            found += [kinds for kinds in reply["signatures"] if kinds not in found]
            self.constants[name] = merge(self.constants.get(name, ()), reply["constants"])
            reason = reason or reply["reason"]
            flat += [kinds for kinds in reply["flat"] if kinds not in flat]
        if not found:
            self.flat[name] = flat
            self.functions[name]["reason"] = reason or "we could not find inputs that tell us anything"
        elif name not in self.dropped and self.affected(name) and (extra := self.options(name, found[0])):
            found.append([*found[0], *extra])
        return found

    def options(self, name: str, kinds: list[str]) -> list[str]:
        """Optional arguments that both versions have, and at least one copes with."""
        replies = self.ask_both("options", [name], kinds=kinds, examples=self.examples_for(name))
        if replies[0] is None:
            self.dropped.pop(name, None)  # it never coped, so this costs us the arguments and not the function
        if None in replies:
            return []
        either = dict.fromkeys(option for reply in replies for option in reply["options"])
        return [o for o in either if all(o.partition("=")[0] in reply["has"] for reply in replies)]

    def examples_for(self, name: str) -> list:
        parts = name.split(".")
        wanted = parts[-2:] if self.old.functions[name]["shown"] else parts[-1:]
        return list(merge(*(self.examples.get(part, ()) for part in wanted)))

    def write(self, name: str, args: tuple) -> str:
        shown = self.old.functions[name]["shown"] or f"{name.rpartition('.')[2]}({', '.join('{}' for _ in args)})"
        return shown.format(*map(repr, args))

    def affected(self, name: str) -> bool:
        """Could the change alter what this function does? If not, no law about it can change either."""
        both = self.old.functions[name], self.new.functions[name]
        # For a method also the class, because the constructor or a class it builds on may be what was edited.
        last = -2 if both[0]["shown"] else -1
        names = {part for n in (name, *(about["defined"] for about in both)) for part in n.split(".")[last:]}
        return self.reach is None or not names.isdisjoint(self.reach) or bool(self.functions[name]["differ"])

    def saw(self, names: Iterable[str]) -> None:
        self.result["edited"] |= dict.fromkeys(self.result["edited"].keys() & set(names), True)

    def compare_answers(self, name: str, accepted: list) -> None:
        about, differ = self.functions[name], []
        # The rest get a short look, in case `edited` missed a way for the change to reach them.
        tries = self.tries if self.affected(name) else min(self.tries, UNAFFECTED)
        for kinds in accepted[:]:
            request = {
                "kinds": kinds, "tries": tries, "seed": self.seed,
                "constants": self.constants[name], "examples": self.examples_for(name),
            }  # fmt: skip
            replies = self.ask_both("answers", [name], **request)
            if replies[0] is None and any("=" in kind for kind in kinds):
                self.dropped.pop(name, None)  # an optional argument it never coped with costs us that argument, not the function
                accepted.remove(kinds)
                continue
            if None in replies:
                return
            if name not in self.flat:
                self.saw(name for reply in replies for name in reply["ran"])
            changed = []
            for asked, (old, new) in enumerate(zip(*(reply["answers"] for reply in replies), strict=True)):
                about["inputs"] += 1
                if None in (old, new):
                    about["unclear"] += 1
                elif not alike(old, new):
                    about["differ"] += 1
                    changed.append(asked)
                elif isinstance(old, str) and old.startswith("raises "):
                    about["raised"] += 1
            if changed:
                inputs = list(cases(**request))
                differ += [inputs[i] for i in changed]
        if not differ:
            return

        def answers_to(args):
            return [self.ask(side, "answer", [name], args=[repr(a) for a in args])["answer"] for side in ("before", "after")]

        def still_differs(args):
            old, new = answers_to(args)
            return None not in (old, new) and not alike(old, new)

        example = self.simplest(differ, still_differs)
        if example:
            self.example[name] = example
            call = self.write(name, example)
            try:
                about["example"] = dict(zip(("call", "before", "after"), (call, *spell(*answers_to(example))), strict=True))
            except Lost:
                pass  # one slow answer too many
        elif name not in self.dropped:
            self.dropped[name] = dict.fromkeys(("before", "after"), "its answers depend on what was asked before")

    def confirm(self) -> None:
        """Ask again about everything we would report. When in doubt, say nothing."""
        changed = [name for name in self.example if name not in self.dropped]
        lost = [name for name, sides in self.dropped.items() if "before" not in sides]
        if not (changed or lost or self.result["broken"] or self.result["quiet"]):
            return
        time.sleep(1.1)  # so that an answer with the time in it is another one now
        with self.old.again() as old, self.new.again() as new:
            for name in changed:
                about, args = self.functions[name], [repr(a) for a in self.example[name]]
                try:
                    answers = [side.ask("answer", [name], args=args)["answer"] for side in (old, new)]
                    sure = None not in answers and spell(*answers) == [about["example"][s] for s in ("before", "after")]
                except (Lost, TypeError):  # TypeError: there was no example to show
                    sure = False
                if not sure:
                    about["example"] = None
                    self.dropped[name] = dict.fromkeys(("before", "after"), "its answers change from one run to the next")
            for name in lost:
                reason = self.dropped[name]["after"]
                if reason == guard.UNSTEADY or self.loses(old, name) or not self.loses(new, name):
                    self.dropped[name]["before"] = f"{reason}, but perhaps not only now"
            for kind, was, now in (("broken", "+.", "-"), ("quiet", "+", ".")):
                kept = []
                for law in self.result[kind]:
                    question = {"shape": law["shape"], "args": law["input"]}
                    try:
                        marks = [side.ask("explain", law["functions"], **question)["mark"] for side in (old, new)]
                    except Lost:
                        continue
                    if marks[0] in was and marks[1] == now:
                        kept.append(law)
                self.result[kind] = kept

    def loses(self, side: Session, name: str) -> bool:
        try:
            side.ask(**self.last_question[name])
        except Lost:
            return True
        return False

    def simplest(self, found: Iterable[tuple], still_true: Callable[[tuple], bool], tidy: bool = True) -> tuple | None:
        """The easiest of `found` to read. None if it does not happen again when asked alone."""
        first = min(found, key=lambda args: len(repr(args)))
        try:
            if not still_true(first):
                return None
            enough = time.monotonic() + SHRINKING
            return shrink(first, lambda args: time.monotonic() < enough and still_true(args)) if tidy else first
        except Lost:
            return None

    def compare_law(self, shape: str, names: list[str], kinds: tuple[str, ...], early_old, early_new) -> None:
        law = shape, names, kinds
        try:
            old = self.marks("before", law, early_old)
            if not _promised(old):
                return
            new = self.marks("after", law, early_new)
        except Lost:
            return
        fails = [i for i, (a, b) in enumerate(zip(old, new, strict=True)) if b == "-" != a]
        silent = [i for i, (a, b) in enumerate(zip(old, new, strict=True)) if a == "+" and b == "."]
        if not fails and not silent:
            for name in names:
                self.functions[name]["laws"] += 1
            return
        inputs = list(cases(**{key: value for key, value in self.about(*law).items() if key != "shape"}))
        was, now = ("+." if fails else "+"), ("-" if fails else ".")

        def explain(args):
            return [self.ask(side, "explain", names, shape=shape, args=[repr(a) for a in args]) for side in ("before", "after")]

        def still_changed(args):
            old, new = explain(args)
            return old["mark"] in was and new["mark"] == now

        changed = fails or silent
        best = [i for i in changed if old[i] == "+"] or changed  # it used to hold here, not merely to say nothing
        if old[best[0]] == "+":
            was = "+"
        example = self.simplest([inputs[i] for i in best], still_changed, tidy=bool(fails))
        if example is None:
            return
        try:
            explained = explain(example)
        except Lost:
            return
        told = [side["calls"] for side in explained]
        if not fails and not any(answer == "too slow" for _, answer in told[1]):
            return  # a function that refuses something new has a changed answer, unless that input was never meant for it
        calls = {call: {"call": call, "before": None, "after": None} for side in told for call, _ in side}
        for side, answers in zip(("before", "after"), told, strict=True):
            for call, answer in answers:
                calls[call][side] = answer
        self.result["broken" if fails else "quiet"].append(
            {
                "shape": shape,
                "functions": names,
                "kind": ", ".join(dict.fromkeys(kinds)),
                "statement": explained[0]["statement"],
                "before": _tally(old),
                "after": _tally(new),
                "newly_fails": len(fails),
                "newly_silent": len(silent),
                "same_inputs": all((a == ".") == (b == ".") for a, b in zip(old, new, strict=True)),
                "input": [repr(a) for a in example],
                "calls": list(calls.values()),
            }
        )

    def settle(self, shared: list[str]) -> None:
        """Decide what happened to each function, then to the whole module."""
        for name in shared:
            about, trouble = self.functions[name], self.dropped.get(name)
            if trouble and trouble.get("after") in ("too slow", "got stuck", "runs out of memory") and name in self.old.slow:
                about |= {"outcome": "unchecked", "reason": "too slow"}  # it was before: which side gives up first is chance
            elif trouble and "before" not in trouble:
                about |= {"outcome": "lost", "reason": trouble["after"]}
            elif trouble:
                about |= {"outcome": "unchecked", "reason": trouble["before"]}
            elif about["differ"]:
                about["outcome"] = "changed"
            elif about["inputs"] > about["unclear"] and name not in self.flat:
                about["outcome"] = "same"
            elif about["laws"] or any(name in law["functions"] for law in self.result["broken"] + self.result["quiet"]):
                about["outcome"] = "laws only"
            elif about["inputs"] and not about["reason"]:
                about["reason"] = "too slow, or returns something we cannot compare"
        for name in shared:
            if self.functions[name]["outcome"] in ("same", "changed", "laws only"):
                self.saw([name, self.old.functions[name]["defined"], self.new.functions[name]["defined"]])
        outcomes = {about["outcome"] for about in self.functions.values()}
        lost = any(module["lost"] for module in self.result["modules"].values())
        if self.result["broken"] or lost or outcomes & {"lost", "gone"}:
            self.result["verdict"] = "broken"
        elif self.result["quiet"] or "changed" in outcomes:
            self.result["verdict"] = "changed"
        else:
            looked = any(self.result["edited"].values()) or not self.result["edited"]
            looked = looked and not self.result["unreached"] and not self.result["unasked"]
            self.result["verdict"] = "same" if looked and outcomes & {"same", "laws only"} else "unchecked"

"""Survey one library with a time budget: python docs/field_notes.py MODULE PYTHON OUT.json

Asks exactly what `almost find` asks. The only differences are the order (single-function laws first,
then pairs, shuffled with a fixed seed) and that it stops when the time is up and says how far it got.
"""

import json
import random
import sys
import tempfile
import time

from almost_laws.shapes import SHAPES
from almost_laws.survey import Lost, Session, SurveyError, laws
from almost_laws.values import merge

SECONDS = 600
TRIES, SEED, PATIENCE = 1000, 0, 10
PAIRS = {shape.name for shape in SHAPES if shape.pair}


def survey(module: str, python: str) -> dict:
    start = time.monotonic()
    skipped, unjudged, signatures, constants, found = {}, {}, {}, {}, []
    with tempfile.TemporaryDirectory() as elsewhere, Session(module, (), python, PATIENCE, elsewhere) as session:
        names = [name for name, about in session.functions.items() if about["first"] == name]
        failed = {name: f"not imported: {reason}" for name, reason in session.failed.items()}
        for name in names:
            try:
                reply = session.ask("audition", [name])
                signatures[name], constants[name] = reply["signatures"], reply["constants"]
                unjudged[name] = reply["reason"] or "no law could be tested on enough inputs"
            except Lost as lost:
                skipped[lost.name] = lost.reason
        questions = list(laws(signatures))
        random.Random("field notes").shuffle(questions)
        questions.sort(key=lambda question: question[0] in PAIRS)
        asked = 0
        for shape, involved, kinds in questions:
            if time.monotonic() - start > SECONDS:
                break
            asked += 1
            if skipped.keys().isdisjoint(involved):
                hints = merge(*(constants[name] for name in involved))
                try:
                    more = {"shape": shape, "kinds": kinds, "tries": TRIES, "seed": SEED, "constants": hints}
                    found.append(session.ask("judge", involved, **more)["law"])
                except Lost as lost:
                    skipped[lost.name] = lost.reason
    kept = [law for law in found if law and skipped.keys().isdisjoint(law["functions"])]
    judged = {law["functions"][0] for law in kept} | skipped.keys()
    return {
        "module": module,
        "functions": names,
        "laws": kept,
        "skipped": skipped,
        "failed": failed,
        "unjudged": {name: reason for name, reason in unjudged.items() if name not in judged},
        "asked": asked,
        "questions": len(questions),
        "seconds": round(time.monotonic() - start),
    }


if __name__ == "__main__":
    module, python, out = sys.argv[1:]
    try:
        report = survey(module, python)
    except SurveyError as error:
        report = {"module": module, "error": str(error)}
    with open(out, "w") as file:
        json.dump(report, file, indent=1)

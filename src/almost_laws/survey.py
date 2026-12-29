"""Survey a module: run the worker, survive whatever the code under test does to it."""

import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
from pathlib import Path


class SurveyError(Exception):
    pass


def survey(
    module: str, path: list | None = None, tries: int = 1000, seed: int = 0, patience: float = 10, python: str = sys.executable
) -> dict:
    """Return {"module", "functions", "laws", "skipped"}. `path` is searched before anything installed.

    `patience` is how many seconds of silence from the worker mean it is stuck.
    """
    search = [str(Path(p).resolve()) for p in path or []]
    report: dict = {"module": module, "functions": [], "laws": [], "skipped": {}}
    request: dict = {"module": module, "path": search, "tries": tries, "seed": seed, "cast": {}, "finished": []}
    while not _run(report, request, patience, python):
        pass
    report["laws"] = [law for law in report["laws"] if not report["skipped"].keys() & set(law["functions"])]
    return report


def _forward(stream, lines: queue.Queue) -> None:
    for line in stream:
        lines.put(line)
    lines.put(None)


def _run(report: dict, request: dict, patience: float, python: str) -> bool:
    """Run one worker. True: the survey is finished. False: a function was dropped, run again."""
    environment = {
        **os.environ,
        "PYTHONPATH": str(Path(__file__).parents[1]),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONHASHSEED": "0",
    }
    blame, laws = None, []
    with tempfile.TemporaryDirectory() as elsewhere, tempfile.TemporaryFile("w+") as errors:
        command = [python, "-m", "almost_laws.worker", json.dumps({**request, "skipped": list(report["skipped"])})]
        worker = subprocess.Popen(
            command, stdout=subprocess.PIPE, stderr=errors, stdin=subprocess.DEVNULL, text=True, cwd=elsewhere, env=environment
        )
        lines: queue.Queue = queue.Queue()
        threading.Thread(target=_forward, args=(worker.stdout, lines), daemon=True).start()
        reason = "killed the worker"
        try:
            while line := lines.get(timeout=patience):
                message = json.loads(line)
                if "done" in message:
                    return True
                if "functions" in message:
                    report["functions"] = message["functions"]
                elif "blame" in message:
                    blame = message["blame"]
                elif "cast" in message:
                    request["cast"][message["cast"]] = message["signatures"]
                elif "law" in message:
                    laws.append(message["law"])
                elif "skipped" in message:
                    report["skipped"][message["skipped"]] = message["reason"]
                elif "finished" in message:
                    request["finished"].append(message["finished"])
                    report["laws"] += laws
                    laws = []
        except queue.Empty:
            reason = "got stuck"
        finally:
            worker.kill()
            worker.wait()
        if blame is None or blame in report["skipped"]:
            errors.seek(0)
            raise SurveyError(f"could not survey {request['module']}: {errors.read().strip()[-2000:] or reason}")
    report["skipped"][blame] = reason
    return False

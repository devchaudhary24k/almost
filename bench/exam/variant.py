"""Second test of Almost. RULE: see bench/EXAM.md in the repository. Never prints a library's name.

  exam.py choose              pick libraries and commits, write list.json
  exam.py practice NAME...    the same on given libraries, then run Almost on what it finds
  exam.py run --src DIR       run a frozen Almost on list.json, write results.json
"""
import ast, concurrent.futures as cf, datetime, json, os, random, re, secrets, shutil, subprocess, sys, tempfile, time, urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

HOME = Path(__file__).resolve().parent
sys.setrecursionlimit(20000)
RANKS, SINCE = 3000, "2022-01-01"
WANT = {"loud": 40, "quiet": 33}
WHY = 'WHY' in os.environ
EACH, ATTEMPTS, LIBRARY_SECONDS, JOBS = 3, 14, 600, 2
LOUD = re.compile(r"\b(fix(es|ed)?|bug(fix)?|regression|incorrect(ly)?|wrong(ly)?)\b", re.I)
QUIET = re.compile(r"\b(refactor\w*|clean(ed|ing)?[ -]?up\w*|simplif\w*|moderni[sz]\w*|lint\w*|ruff|pyupgrade|black|reformat\w*|typing|type[ -]?hints?|annotat\w*|mypy|optimi[sz]\w*|tidy|unused|dead code)\b", re.I)
NOT_QUIET = re.compile(r"\b(add(s|ed)?|support\w*|feat\w*|breaking|deprecat\w*|drop\w*|behaviou?r)\b", re.I)
SKIP_NAME = re.compile(r"^types-|-stubs$|^pytest$")
UVPY = Path(subprocess.run(["uv", "python", "find", "3.12"], capture_output=True, text=True, check=True).stdout.strip()).resolve().parents[1]


def sh(*command, timeout=120, check=True, **more):
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "true"}
    return subprocess.run([str(c) for c in command], capture_output=True, text=True, timeout=timeout, check=check, env=env, **more)


def boxed(work: Path, command, cwd: Path, timeout=90, path="", binds=()):
    """No network, no home directory, nothing writable but `work`."""
    box = ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/home", "--tmpfs", "/tmp", "--tmpfs", "/run",
           "--ro-bind", UVPY.parent, UVPY.parent, "--bind", work, work]
    for b in binds:
        box += ["--ro-bind", b, b]
    box += ["--unshare-all", "--die-with-parent", "--new-session", "--clearenv", "--setenv", "PATH", "/usr/bin:/bin", "--setenv", "HOME", "/tmp",
            "--setenv", "LANG", "C.UTF-8", "--setenv", "PYTHONDONTWRITEBYTECODE", "1", "--setenv", "PYTHONPATH", path, "--chdir", cwd]
    return sh("nice", *box, *command, timeout=timeout, check=False)


def skeleton(code):
    tree = ast.parse(code)
    for n in ast.walk(tree):
        if isinstance(n, ast.arg): n.annotation = None
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)): n.returns = None
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module)) and ast.get_docstring(n) is not None:
            n.body = n.body[1:]
    return ast.dump(tree)


def is_test(path):
    parts = path.split("/")
    return any(p in ("test", "tests", "testing") for p in parts[:-1]) or bool(re.match(r"test_.*\.py$|.*_test\.py$|conftest\.py$", parts[-1]))


class Library:
    def __init__(self, project, work, pinned=None):
        self.project, self.work, self.pinned = project, work, pinned
        self.repo, self.venv, self.python = work / "repo", work / "venv", work / "venv/bin/python"

    def git(self, *a, check=True):
        return sh("git", "-C", self.repo, *a, check=check).stdout

    def fetch(self):
        if self.pinned:
            self.github = self.pinned["github"]
        else:
            with urllib.request.urlopen(f"https://pypi.org/pypi/{self.project}/json", timeout=30) as r:
                about = json.load(r)
            files = [u["filename"] for u in about["urls"]]
            if not any(f.endswith("none-any.whl") and "py3" in f for f in files) or any(f.endswith(".whl") and "none-any" not in f for f in files):
                return "not pure Python"
            info = about["info"]
            links = " ".join([*(info["project_urls"] or {}).values(), info["home_page"] or ""])
            found = [m for m in re.findall(r"github\.com/([\w.-]+/[\w.-]+)", links) if not m.startswith("sponsors/")]
            if not found: return "no repository"
            self.github = found[0].removesuffix(".git")
        try:
            sh("git", "clone", "-q", "--single-branch", "--no-tags", "--no-checkout", f"--shallow-since={SINCE}", f"https://github.com/{self.github}", self.repo, timeout=240)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            return "could not clone"
        if sum(f.stat().st_size for f in self.repo.rglob("*") if f.is_file()) > 200e6: return "too big"
        self.head = self.pinned["head"] if self.pinned else self.git("rev-parse", "HEAD").strip()

    def show(self, commit, path):
        return self.git("show", f"{commit}:{path}", check=False)

    def install(self):
        sh("uv", "venv", "-q", "--python", "3.12", self.venv)
        def pip(*what, timeout=240):
            return sh("uv", "pip", "install", "-q", "--only-binary", ":all:", "--python", self.python, *what, timeout=timeout, check=False).returncode == 0
        if self.pinned:
            (self.work / "req.txt").write_text(self.pinned["requirements"])
            return None if pip("-r", self.work / "req.txt") else "could not install"
        if not pip(self.project, "pytest"): return "could not install"
        import tomllib
        try: config = tomllib.loads(self.show(self.head, "pyproject.toml"))
        except Exception: config = {}
        groups = config.get("dependency-groups", {}); extras = config.get("project", {}).get("optional-dependencies", {})
        for table in (groups, extras):
            for name in ("test", "tests", "testing", "dev"):
                if some := [x for x in table.get(name, []) if isinstance(x, str) and not re.match(rf"{re.escape(self.project)}\b", x, re.I)]: pip(*some)
        for path in self.git("ls-tree", "-r", "--name-only", self.head).splitlines():
            if re.fullmatch(r"(requirements/|tests?/)?(requirements[-_])?(test|tests|testing|dev)([-_]requirements)?\.txt|requirements[-_](test|tests|dev)\.txt", path):
                f = self.work / "extra.txt"; f.write_text(self.show(self.head, path)); pip("-r", f)
        pip("pytest-asyncio"); pip("pytest-mock"); pip("pytest-cov"); pip("hypothesis")
        self.requirements = sh("uv", "pip", "freeze", "--python", self.python).stdout
        if re.search(r"^-e|file://", self.requirements, re.M): return "odd requirements"

    def find_package(self):
        site = self.venv / "lib/python3.12/site-packages"
        info = [d for d in site.glob("*.dist-info") if re.sub(r"[-_.]+", "-", d.name.split("-")[0]).lower() == re.sub(r"[-_.]+", "-", self.project).lower()]
        if not info: return "no package"
        tops = {l.split("/")[0] for l in (info[0] / "RECORD").read_text().splitlines() if re.match(r"\w+/__init__\.py,", l)}
        files = set(self.git("ls-tree", "-r", "--name-only", self.head).splitlines())
        places = [(t, base) for t in sorted(tops) if not is_test(t + "/x") for base in ("", "src/") if f"{base}{t}/__init__.py" in files]
        if len(places) > 1: places = [p for p in places if p[0].lower() == re.sub(r"[-.]", "_", self.project).lower()]
        if len(places) != 1: return "no single package in the usual place"
        self.package, self.base = places[0]
        self.generated = [f for f in (site / self.package).rglob("*version*.py") if f"{self.base}{f.relative_to(site)}" not in files]
        self.site = site

    def tree(self, commit, name, overlay=None):
        target = self.work / "trees" / name
        shutil.rmtree(target, ignore_errors=True); target.mkdir(parents=True)
        archive = subprocess.Popen(["git", "-C", self.repo, "archive", commit], stdout=subprocess.PIPE)
        subprocess.run(["tar", "-x", "-C", target], stdin=archive.stdout, check=True); archive.wait()
        for f in self.generated:
            to = target / self.base / f.relative_to(self.site)
            if not to.exists() and to.parent.exists(): shutil.copy(f, to)
        return target

    def ask(self, tree, code):
        r = boxed(self.work, [self.python, "-W", "ignore", "-c", code], tree, 60, str(tree / self.base))
        return r.stdout.strip().splitlines()[-1] if r.returncode == 0 and r.stdout.strip() else None

    def imports(self, tree, modules):
        code = "import importlib,json\nfrom pathlib import Path\nout={}\n" + f"for n in {modules!r}:\n" + f""" m=importlib.import_module(n)
 assert Path(m.__file__).is_relative_to({str(tree)!r})
 for k,v in vars(m).items():
  if not k.startswith('_') and str(getattr(v,'__module__','')).split('.')[0]=={self.package!r} and callable(v):
   out[n+'.'+k]=sorted(a for a in dir(v) if not a.startswith('_')) if isinstance(v,type) else []
print(json.dumps(out))"""
        answer = self.ask(tree, code)
        return None if answer is None else json.loads(answer)

    def tests(self, tree, files):
        out = self.work / "junit.xml"; out.unlink(missing_ok=True)
        try:
            boxed(self.work, [self.python, "-W", "ignore", "-m", "pytest", "-q", "-o", "addopts=", "-o", "filterwarnings=", "-p", "no:cacheprovider", f"--junitxml={out}", *files], tree, 90, f"{tree / self.base}:{tree}")
            cases = ET.parse(out).getroot().iter("testcase")
        except (subprocess.TimeoutExpired, ET.ParseError, FileNotFoundError): return {}
        result = {}
        for c in cases:
            kinds = {k.tag for k in c}
            result[f"{c.get('classname')}::{c.get('name')}"] = "skip" if "skipped" in kinds else "error" if "error" in kinds else "fail" if "failure" in kinds else "pass"
        return result

    def commits(self, log):
        left, tried, chosen, started = {"loud": EACH, "quiet": EACH}, {"loud": 0, "quiet": 0}, [], time.monotonic(); self.why = why = {}
        def no(reason): why[reason] = why.get(reason, 0) + 1
        for entry in self.git("log", "--first-parent", "-4000", "--format=%H%x00%P%x00%cI%x00%B%x01", self.head).split("\x01"):
            if not entry.strip() or not any(left.values()): continue
            if time.monotonic() - started > LIBRARY_SECONDS: break
            commit, parents, when, message = entry.strip().split("\x00")
            lines = [l for l in message.splitlines() if l.strip()] or [""]
            title = lines[1] if lines[0].startswith("Merge pull request") and len(lines) > 1 else lines[0]
            if not parents or lines[0].startswith(("Merge branch", "Merge remote", "Revert")): continue
            loud, quiet = bool(LOUD.search(title)), bool(QUIET.search(title)) and not NOT_QUIET.search(title)
            if loud == quiet: continue
            kind = "loud" if loud else "quiet"
            if not left[kind] or tried[kind] >= ATTEMPTS: continue
            old = parents.split()[0]
            if sh("git", "-C", self.repo, "cat-file", "-e", old, check=False).returncode: continue
            changes = [l.split("\t") for l in self.git("diff", "--name-status", "--no-renames", old, commit).splitlines()]
            root = f"{self.base}{self.package}/"
            inside = [(s, p) for s, p in changes if p.startswith(root) and p.endswith(".py") and not is_test(p)]
            tests = [(s, p) for s, p in changes if is_test(p)]
            if not inside or any(s != "M" for s, _ in inside): no(kind + ' files'); continue
            if (kind == "loud") != any(p.endswith(".py") and s != "D" and "conftest" not in p for s, p in tests) or (kind == "quiet" and tests): no(kind + ' tests touched or not'); continue
            try: edited = [p for _, p in inside if skeleton(self.show(old, p)) != skeleton(self.show(commit, p))]
            except SyntaxError: no(kind + ' syntax'); continue
            if not 1 <= len(edited) <= 3: no(kind + ' size'); continue
            tried[kind] += 1
            modules = [p[len(self.base):-3].removesuffix("/__init__").replace("/", ".") for p in edited]
            before, after = self.tree(old, "before"), self.tree(commit, "after")
            try: names = self.imports(before, modules), self.imports(after, modules)
            except subprocess.TimeoutExpired: no(kind + ' slow import'); continue
            if None in names: no(kind + ' import'); continue
            row = {"commit": commit, "parent": old, "date": when, "expected": kind, "title": title, "modules": modules}
            if kind == "quiet":
                if any(k not in names[1] or not set(v) <= set(names[1][k]) for k, v in names[0].items()): no(kind + ' names lost'); continue
            else:
                for s, p in tests:
                    if s == "D": (before / p).unlink(missing_ok=True)
                    else: (before / p).parent.mkdir(parents=True, exist_ok=True); shutil.copy(after / p, before / p)
                files = [p for s, p in tests if s != "D" and re.match(r"test_.*\.py$|.*_test\.py$|tests?\.py$", p.split("/")[-1])]
                if not files: no(kind + ' no test file'); continue
                new, was = self.tests(after, files), self.tests(before, files)
                proof = [t for t, r in new.items() if r == "pass" and was.get(t) == "fail"]
                if not proof: no(f'loud unproven {len(new)}/{len(was)}'); continue
                again, once = self.tests(after, files), self.tests(before, files)
                proof = [t for t in proof if again.get(t) == "pass" and once.get(t) == "fail"]
                if not proof: no(f'loud unproven {len(new)}/{len(was)}'); continue
                row["proof"] = proof
            left[kind] -= 1; chosen.append(row)
        return chosen


def process(job):
    index, project = job
    work = Path(tempfile.mkdtemp(prefix="exam-")); started = time.monotonic()
    try:
        lib = Library(project, work)
        for step in (lib.fetch, lib.install, lib.find_package):
            if why := step(): return index, why, None, time.monotonic() - started
        rows = lib.commits(None)
        about = {"project": project, "github": lib.github, "head": lib.head, "package": lib.package, "base": lib.base, "requirements": lib.requirements, "commits": rows}
        return index, f"{sum(r['expected'] == 'loud' for r in rows)} loud {sum(r['expected'] == 'quiet' for r in rows)} quiet {lib.why if WHY else ''}", about, time.monotonic() - started
    except Exception as e:
        return index, f"trouble: {type(e).__name__}", None, time.monotonic() - started
    finally:
        shutil.rmtree(work, ignore_errors=True)


def choose():
    out = HOME / "progress.json"
    state = json.loads(out.read_text()) if out.exists() else {"seed": secrets.token_hex(32), "started": str(datetime.date.today()), "seen": {}}
    out.write_text(json.dumps(state))
    excluded = {n.strip().lower().replace("_", "-") for n in (HOME / "excluded.txt").read_text().split()}
    names = [r["project"] for r in json.loads((HOME / "ranking.json").read_text())["rows"][:RANKS]]
    names = [n for n in names if n.lower() not in excluded and not SKIP_NAME.search(n)]
    random.Random(state["seed"]).shuffle(names)
    def picked():
        """In the shuffled order, so that a fast library has no advantage."""
        got, count = [], {"loud": 0, "quiet": 0}
        for i in range(len(names)):
            if str(i) not in state["seen"]: return got, count, False
            about = state["seen"][str(i)]["about"]
            keep = []
            for row in (about or {"commits": []})["commits"]:
                if about["github"].lower() in {g["github"].lower() for g in got}: break
                if count[row["expected"]] < WANT[row["expected"]]: count[row["expected"]] += 1; keep.append(row)
            if keep: got.append({**about, "commits": keep})
            if count == WANT: return got, count, True
        return got, count, True
    with cf.ThreadPoolExecutor(JOBS) as pool:
        todo = iter([(i, n) for i, n in enumerate(names) if str(i) not in state["seen"]])
        running = {pool.submit(process, j) for j in (next(todo), next(todo))}
        while running:
            done, running = cf.wait(running, return_when=cf.FIRST_COMPLETED)
            for f in done:
                i, note, about, seconds = f.result()
                state["seen"][str(i)] = {"note": note, "about": about}; out.write_text(json.dumps(state))
                got, count, finished = picked()
                print(f"#{i} {seconds:.0f}s {note} | so far {count} from {len(got)}", flush=True)
                if not finished: running.add(pool.submit(process, next(todo)))
    got, count, _ = picked()
    (HOME / "list.json").write_text(json.dumps({"seed": state["seed"], "salt": secrets.token_hex(32), "started": state["started"], "libraries": got}, indent=1))
    print("done", count, len(got))


def judge(lib, row, src):
    """What a person would see: `almost diff PACKAGE` in a repository with the two versions."""
    repo = lib.work / "judge"; shutil.rmtree(repo, ignore_errors=True)
    after = lib.tree(row["commit"], "after"); before = lib.tree(row["parent"], "before")
    shutil.copytree(before, repo, symlinks=True)
    git = lambda *a: sh("git", "-C", repo, "-c", "user.name=x", "-c", "user.email=x@x", "-c", "commit.gpgsign=false", *a)
    # A generated file is in a developer's working tree, but not in any commit.
    generated = [f"{lib.base}{f.relative_to(lib.site)}" for f in lib.generated]
    def commit(message):
        git("add", "-Af")
        if generated: git("rm", "-q", "--cached", "--ignore-unmatch", "--", *generated)
        git("commit", "-qm", message, "--no-verify", "--allow-empty")
    git("init", "-q"); commit("before")
    for f in repo.iterdir():
        if f.name != ".git": shutil.rmtree(f) if f.is_dir() and not f.is_symlink() else f.unlink()
    shutil.copytree(after, repo, dirs_exist_ok=True, symlinks=True)
    # The new tests would give the answer away, so the new version carries the old ones.
    for line in lib.git("diff", "--name-only", "--no-renames", row["parent"], row["commit"]).splitlines():
        if is_test(line):
            (repo / line).unlink(missing_ok=True)
            if (before / line).exists(): (repo / line).parent.mkdir(parents=True, exist_ok=True); shutil.copy2(before / line, repo / line)
    commit("after")
    started = time.monotonic(); answers = {}
    for name, more in (("text", []), ("json", ["--json"])):
        try:
            r = boxed(lib.work, [UVPY / "bin/python3.12", "-m", "almost_laws", "diff", lib.package, "--base", "HEAD~1", "--python", lib.python, "--path", repo / lib.base, *more], repo, 300, str(src), [src])
            answers[name] = r.stdout or r.stderr[-2000:]; answers["code"] = r.returncode
        except subprocess.TimeoutExpired:
            answers[name] = "longer than 300 s"; break
    return {**row, **answers, "seconds": round(time.monotonic() - started)}


if __name__ == "__main__":
    if sys.argv[1] == "choose": choose()
    elif sys.argv[1] == "practice":
        src = Path(sys.argv[2]).resolve()
        for name in sys.argv[3:]:
            i, note, about, s = process((0, name)); print(name, note, f"{s:.0f}s")
            if not about: continue
            work = Path(tempfile.mkdtemp(prefix="exam-")); lib = Library(name, work, about)
            for step in (lib.fetch, lib.install, lib.find_package): assert not step()
            for row in about["commits"]:
                r = judge(lib, row, src); print("  ", row["expected"], row["commit"][:8], row["title"][:60], row["modules"], len(row.get("proof", [])), r.get("code"), r["seconds"], "|", r["text"].strip()[:160].replace("\n", " "))
            shutil.rmtree(work)
    elif sys.argv[1] == "verify":  # everything the run needs, except Almost
        def again(about):
            work = Path(tempfile.mkdtemp(prefix="exam-")); lib = Library(about["project"], work, about); bad = []
            try:
                for step in (lib.fetch, lib.install, lib.find_package):
                    if why := step(): return [why] * len(about["commits"])
                for r in about["commits"]:
                    trees = lib.tree(r["parent"], "before"), lib.tree(r["commit"], "after")
                    if None in [lib.imports(t, r["modules"]) for t in trees]: bad.append("import"); continue
                    if r["expected"] == "loud":
                        changed = [p for p in lib.git("diff", "--name-only", "--no-renames", r["parent"], r["commit"]).splitlines() if is_test(p)]
                        for p in changed:
                            (trees[0] / p).unlink(missing_ok=True)
                            if (trees[1] / p).exists(): (trees[0] / p).parent.mkdir(parents=True, exist_ok=True); shutil.copy(trees[1] / p, trees[0] / p)
                        files = [p for p in changed if (trees[1] / p).exists() and re.match(r"test_.*\.py$|.*_test\.py$|tests?\.py$", p.split("/")[-1])]
                        was, new = lib.tests(trees[0], files), lib.tests(trees[1], files)
                        if not any(was.get(t) == "fail" and new.get(t) == "pass" for t in r["proof"]): bad.append("proof")
                return bad
            except Exception as e: return [type(e).__name__]
            finally: shutil.rmtree(work, ignore_errors=True)
        with cf.ThreadPoolExecutor(JOBS) as pool:
            for i, bad in enumerate(pool.map(again, json.loads((HOME / "list.json").read_text())["libraries"])): print(i, bad or "ok", flush=True)
    elif sys.argv[1] == "run":
        src = Path(sys.argv[sys.argv.index("--src") + 1]).resolve(); results = []
        def one(about):
            work = Path(tempfile.mkdtemp(prefix="exam-")); lib = Library(about["project"], work, about)
            try:
                for step in (lib.fetch, lib.install, lib.find_package):
                    if why := step(): return [{**r, "text": f"HARNESS: {why}"} for r in about["commits"]]
                return [{"project": about["project"], **judge(lib, r, src)} for r in about["commits"]]
            finally: shutil.rmtree(work, ignore_errors=True)
        with cf.ThreadPoolExecutor(JOBS) as pool:
            for i, rows in enumerate(pool.map(one, json.loads((HOME / "list.json").read_text())["libraries"])):
                results += rows; (HOME / "results.json").write_text(json.dumps(results, indent=1)); print(f"library {i} done", flush=True)

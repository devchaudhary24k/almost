"""The 'before' side of a comparison: an older revision, unpacked beside the working tree.

Uses `git archive`, so the user's checkout, index and worktree list are never touched.
"""

import contextlib
import shutil
import subprocess
import tarfile
import tempfile
from collections.abc import Iterable, Iterator
from pathlib import Path

DEPENDENCY_FILES = ("pyproject.toml", "uv.lock", "poetry.lock", "pdm.lock", "setup.py", "setup.cfg", "requirements*.txt")


class GitError(Exception):
    pass


def git(*args: str, cwd: Path) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if done.returncode:
        raise GitError(done.stderr.strip() or f"git {args[0]} failed")
    return done.stdout.strip()


def root(directory: Path) -> Path:
    return Path(git("rev-parse", "--show-toplevel", cwd=directory))


def fork_point(repository: Path, base: str) -> str:
    """The commit this work started from, so changes made on `base` since then are not blamed on us."""
    commit = git("rev-parse", "--verify", "--end-of-options", f"{base}^{{commit}}", cwd=repository)
    try:
        return git("merge-base", commit, "HEAD", cwd=repository)
    except GitError:
        raise GitError(f"HEAD and {base} share no history here. A shallow clone needs its full history first") from None


def dependencies_changed(repository: Path, commit: str) -> bool:
    return bool(git("diff", "--name-only", commit, "--", *(f":(glob)**/{name}" for name in DEPENDENCY_FILES), cwd=repository))


def add_generated(repository: Path, tree: Path, packages: Iterable[Path]) -> None:
    """Give an old tree the files that git ignores, such as a `_version.py` made by the build. No commit has them."""
    inside = [str(package.relative_to(repository)) for package in packages if package.is_dir()]
    if not inside:
        return
    ignored = git("ls-files", "-z", "--others", "--ignored", "--exclude-standard", "--", *inside, cwd=repository)
    for name in filter(None, ignored.split("\0")):
        source, target = repository / name, tree / name
        if "__pycache__" in source.parts or source.is_symlink() or not source.is_file() or target.exists():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)


@contextlib.contextmanager
def unpacked(repository: Path, commit: str) -> Iterator[Path]:
    with tempfile.TemporaryDirectory(prefix="almost-") as directory:
        archive = Path(directory, "before.tar")
        git("archive", "--format=tar", f"--output={archive}", commit, cwd=repository)
        tree = Path(directory, "before")
        with tarfile.open(archive) as tar:
            tar.extractall(tree, filter="data")
        yield tree

import pytest

from almost_laws.revisions import GitError, dependencies_changed, fork_point, git, root, unpacked


@pytest.fixture
def repository(tmp_path):
    def commit(message):
        git("add", "-A", cwd=tmp_path)
        git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", message, cwd=tmp_path)

    git("init", "-qb", "main", cwd=tmp_path)
    (tmp_path / "cart.py").write_text("old")
    commit("old")
    git("switch", "-qc", "work", cwd=tmp_path)
    (tmp_path / "cart.py").write_text("new")
    commit("new")
    git("switch", "-q", "main", cwd=tmp_path)
    (tmp_path / "other.py").write_text("someone else's work")
    commit("elsewhere")
    git("switch", "-q", "work", cwd=tmp_path)
    return tmp_path


def test_before_is_where_the_work_began_not_the_tip_of_main(repository):
    with unpacked(repository, fork_point(repository, "main")) as before:
        assert (before / "cart.py").read_text() == "old"
        assert not (before / "other.py").exists()
    assert not before.exists()
    assert (repository / "cart.py").read_text() == "new"
    assert git("status", "--porcelain", cwd=repository) == ""


def test_notices_changed_dependencies_even_uncommitted(repository):
    commit = fork_point(repository, "main")
    assert not dependencies_changed(repository, commit)
    (repository / "requirements-dev.txt").write_text("x")
    git("add", "-N", "requirements-dev.txt", cwd=repository)
    assert dependencies_changed(repository, commit)


def test_says_what_git_said(repository, tmp_path_factory):
    with pytest.raises(GitError, match="Needed a single revision"):
        fork_point(repository, "no-such-branch")
    with pytest.raises(GitError):
        fork_point(repository, "--output=/tmp/x")
    with pytest.raises(GitError, match="not a git repository"):
        root(tmp_path_factory.mktemp("plain"))

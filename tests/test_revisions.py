import json

import pytest

from almost_laws.cli import main
from almost_laws.revisions import GitError, dependencies_changed, fork_point, git, root, unpacked

CART = "def total(prices: list[int]) -> int:\n    return {}\n"


@pytest.fixture
def repository(tmp_path):
    def commit(message):
        git("add", "-A", cwd=tmp_path)
        git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", message, cwd=tmp_path)

    git("init", "-qb", "main", cwd=tmp_path)
    (tmp_path / "cart.py").write_text(CART.format("sum(prices)"))
    commit("old")
    git("switch", "-qc", "work", cwd=tmp_path)
    (tmp_path / "cart.py").write_text(CART.format("sum(prices) - (prices[0] // 10 if prices else 0)"))
    commit("new")
    git("switch", "-q", "main", cwd=tmp_path)
    (tmp_path / "other.py").write_text("someone else's work")
    commit("elsewhere")
    git("switch", "-q", "work", cwd=tmp_path)
    return tmp_path


def test_before_is_where_the_work_began_not_the_tip_of_main(repository):
    with unpacked(repository, fork_point(repository, "main")) as before:
        assert (before / "cart.py").read_text() == CART.format("sum(prices)")
        assert not (before / "other.py").exists()
    assert not before.exists()
    assert (repository / "cart.py").read_text() != CART.format("sum(prices)")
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


def test_diff_from_inside_a_repository(repository, monkeypatch, capsys):
    monkeypatch.chdir(repository)
    monkeypatch.delenv("VIRTUAL_ENV", raising=False)
    assert main(["diff", "cart", "--base", "main"]) == 0
    assert "the order of items now changes the result" in capsys.readouterr().out
    assert main(["diff", "cart", "--base", "main", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["verdict"] == "broken"
    assert result["base"] == fork_point(repository, "main")


def test_diff_says_when_it_could_not_compare(repository, monkeypatch, capsys):
    monkeypatch.chdir(repository)
    assert main(["diff", "cart", "--base", "nowhere"]) == 2
    assert main(["diff", "cart", "--base", "main", "--path", "/"]) == 2
    assert "outside this repository" in capsys.readouterr().err
    assert main(["diff", "json", "--base", "main"]) == 2

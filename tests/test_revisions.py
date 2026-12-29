import json

import pytest

from almost_laws.cli import main
from almost_laws.revisions import GitError, add_generated, dependencies_changed, fork_point, git, root, unpacked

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


def test_files_made_by_a_build_are_there_for_the_old_version_too(tmp_path, monkeypatch, capsys):
    def commit(answer):
        (tmp_path / "shop" / "__init__.py").write_text("from shop._version import version\n" + CART.format(answer))
        git("add", "-A", cwd=tmp_path)
        git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "x", cwd=tmp_path)

    git("init", "-qb", "main", cwd=tmp_path)
    (tmp_path / "shop").mkdir()
    (tmp_path / ".gitignore").write_text("_version.py\nsecrets/\n")
    commit("sum(prices)")
    commit("len(prices)")
    (tmp_path / "shop" / "_version.py").write_text("version = '1'")
    (tmp_path / "secrets").mkdir()
    (tmp_path / "secrets" / "key").write_text("not part of the package")
    monkeypatch.chdir(tmp_path)
    assert main(["diff", "shop", "--base", "HEAD~1"]) == 0
    assert "shop.total" in capsys.readouterr().out
    with unpacked(tmp_path, "HEAD~1") as before:
        add_generated(tmp_path, before, [tmp_path / "shop"])
        assert (before / "shop" / "_version.py").exists()
        assert not (before / "secrets").exists()


def test_diff_says_when_it_could_not_compare(repository, monkeypatch, capsys):
    monkeypatch.chdir(repository)
    assert main(["diff", "cart", "--base", "nowhere"]) == 2
    assert main(["diff", "cart", "--base", "main", "--path", "/"]) == 2
    assert "outside this repository" in capsys.readouterr().err
    assert main(["diff", "json", "--base", "main"]) == 2

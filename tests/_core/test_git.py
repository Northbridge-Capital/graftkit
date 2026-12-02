"""``GitCLI`` against real git: bare remotes, clones, and ``gh`` answered in Python."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from cli_interview_kit import CliError

from graftkit._core import git as git_module
from graftkit._core.git import GitCLI
from graftkit._core.process import run_program

from builders import git


class Gh:
    """Answers ``gh`` as GitHub would for local bare remotes, recording every call."""

    def __init__(self, remotes: dict[str, Path]) -> None:
        self.remotes = remotes
        self.permission = "WRITE"
        self.calls: list[tuple[str, ...]] = []

    def __call__(self, program: str, *args: str, cwd: Path | None = None) -> bytes:
        if program != "gh":
            return run_program(program, *args, cwd=cwd)
        self.calls.append(args)
        if args[:2] == ("repo", "clone"):
            repository, folder, _, *flags = args[2:]
            return run_program("git", "clone", "-q", *flags, str(self.remotes[repository]), folder)
        if args[:2] == ("repo", "view"):
            access = {"nameWithOwner": "acme/repo", "viewerPermission": self.permission}
            return json.dumps(access).encode()
        return b"https://github.com/acme/repo/pull/7\n"

    def cloned(self) -> bool:
        return any(call[:2] == ("repo", "clone") for call in self.calls)


class Checkout:
    """A bare remote and a clone of it with one commit, its ``main`` pushed."""

    def __init__(self, folder: Path) -> None:
        self.remote = folder / "remote.git"
        self.work = folder / "work"
        _ = git("init", "-q", "--bare", "-b", "main", str(self.remote), cwd=folder)
        _ = git("clone", "-q", str(self.remote), str(self.work), cwd=folder)
        _ = (self.work / ".gitignore").write_text(".claude/\n")
        _ = (self.work / "README.md").write_text("x")
        _ = git("add", "-A", cwd=self.work)
        _ = git("commit", "-q", "-m", "init", cwd=self.work)
        _ = git("push", "-q", "origin", "HEAD:main", cwd=self.work)

    def branch(self) -> str:
        return git("rev-parse", "--abbrev-ref", "HEAD", cwd=self.work).strip()

    def push(self, text: str) -> None:
        """Push a commit to the remote from a second clone."""
        other = self.work.parent / "other"
        if not other.exists():
            _ = git("clone", "-q", str(self.remote), str(other), cwd=self.work.parent)
        _ = git("pull", "-q", cwd=other)
        _ = (other / "file.txt").write_text(text)
        _ = git("add", "-A", cwd=other)
        _ = git("commit", "-q", "-m", text, cwd=other)
        _ = git("push", "-q", "origin", "HEAD:main", cwd=other)


@pytest.fixture
def checkout(tmp_path: Path) -> Checkout:
    return Checkout(tmp_path)


@pytest.fixture
def gh(checkout: Checkout, monkeypatch: pytest.MonkeyPatch) -> Gh:
    fake = Gh({"acme/repo": checkout.remote})
    monkeypatch.setattr(git_module, "run_program", fake)
    return fake


def test_clone_sets_the_config_as_it_clones(gh: Gh, tmp_path: Path) -> None:
    folder = tmp_path / "clone"
    GitCLI().clone("acme/repo", folder, {"user.name": "Ada Bot", "user.email": "ada@example.com"})
    assert git("config", "--local", "user.name", cwd=folder).strip() == "Ada Bot"
    assert git("config", "--local", "user.email", cwd=folder).strip() == "ada@example.com"
    assert ("repo", "clone", "acme/repo", str(folder), "--") == gh.calls[0][:5]


def test_origin_branch_and_cleanliness(checkout: Checkout, tmp_path: Path) -> None:
    cli = GitCLI()
    assert cli.origin(checkout.work) == str(checkout.remote)
    _ = git("config", "url.https://example.com/.insteadOf", str(checkout.remote), cwd=checkout.work)
    assert cli.origin(checkout.work) == str(checkout.remote)
    _ = git("remote", "remove", "origin", cwd=checkout.work)
    assert cli.origin(checkout.work) is None
    assert cli.branch(checkout.work) == "main"
    assert cli.is_clean(checkout.work)
    _ = git("config", "status.showUntrackedFiles", "no", cwd=checkout.work)
    _ = (checkout.work / "mine.txt").write_text("the user's")
    assert not cli.is_clean(checkout.work)
    with pytest.raises(CliError, match="`git status` failed"):
        _ = cli.is_clean(tmp_path)


def test_fast_forward_says_whether_it_moved(checkout: Checkout) -> None:
    cli = GitCLI()
    assert not cli.fast_forward(checkout.work)
    checkout.push("second")
    assert cli.fast_forward(checkout.work)
    assert (checkout.work / "file.txt").read_text() == "second"


def test_fast_forward_refuses_a_diverged_clone(checkout: Checkout) -> None:
    checkout.push("theirs")
    _ = (checkout.work / "mine.txt").write_text("mine")
    _ = git("add", "-A", cwd=checkout.work)
    _ = git("commit", "-q", "-m", "mine", cwd=checkout.work)
    with pytest.raises(CliError, match="`git pull` failed"):
        _ = GitCLI().fast_forward(checkout.work)
    assert (checkout.work / "mine.txt").exists()


def test_propose_clones_changes_pushes_and_opens(checkout: Checkout, gh: Gh) -> None:
    def change(clone: Path) -> None:
        _ = (clone / "new.md").write_text("new")

    url = GitCLI().propose("acme/repo", "promote/x", "Add x", "body", change)
    assert url == "https://github.com/acme/repo/pull/7"
    assert "promote/x" in git("ls-remote", "--heads", str(checkout.remote), cwd=checkout.work)


@pytest.mark.usefixtures("gh")
def test_propose_here_stages_everything_the_change_wrote(checkout: Checkout) -> None:
    def apply() -> None:
        (checkout.work / ".claude").mkdir()  # ignored by .gitignore, still part of the change
        _ = (checkout.work / ".claude" / "x").write_text("ignored")
        _ = (checkout.work / "README.md").write_text("changed")

    url = GitCLI().propose_here(checkout.work, "update/y", "Update", "body", apply)
    assert url.endswith("/pull/7")
    assert "update/y" in git("ls-remote", "--heads", str(checkout.remote), cwd=checkout.work)


@pytest.mark.usefixtures("gh")
def test_propose_here_needs_a_clean_checkout(checkout: Checkout) -> None:
    _ = (checkout.work / "README.md").write_text("dirty")
    with pytest.raises(CliError, match="uncommitted changes"):
        _ = GitCLI().propose_here(checkout.work, "update/z", "t", "b", lambda: None)


@pytest.mark.usefixtures("gh")
def test_untracked_files_count_even_when_git_hides_them(checkout: Checkout) -> None:
    _ = git("config", "status.showUntrackedFiles", "no", cwd=checkout.work)
    mine = checkout.work / "mine.txt"
    _ = mine.write_text("the user's")
    with pytest.raises(CliError, match="uncommitted changes"):
        _ = GitCLI().propose_here(checkout.work, "update/z", "t", "b", lambda: None)
    assert mine.read_text() == "the user's"


@pytest.mark.usefixtures("gh")
def test_a_failed_change_leaves_the_checkout_as_it_was(checkout: Checkout) -> None:
    def broken() -> None:
        _ = (checkout.work / "README.md").write_text("half done")
        _ = (checkout.work / "new.md").write_text("new")
        raise CliError("resolution failed")

    with pytest.raises(CliError, match="resolution failed"):
        _ = GitCLI().propose_here(checkout.work, "update/x", "t", "b", broken)
    assert checkout.branch() == "main"
    assert git("status", "--porcelain", cwd=checkout.work) == ""
    assert "update/x" not in git("branch", cwd=checkout.work)


def test_proposing_without_write_access_fails_before_anything_is_written(
    checkout: Checkout, gh: Gh
) -> None:
    gh.permission = "READ"
    applied: list[str] = []
    message = r"has READ access to acme/repo; opening a pull request there needs WRITE"
    with pytest.raises(CliError, match=message):
        _ = GitCLI().propose("acme/repo", "promote/x", "t", "b", lambda c: applied.append("x"))
    with pytest.raises(CliError, match=message):
        _ = GitCLI().propose_here(checkout.work, "update/x", "t", "b", lambda: applied.append("x"))
    assert applied == []
    assert not gh.cloned()
    assert checkout.branch() == "main"
    assert "update/x" not in git("branch", cwd=checkout.work)


@pytest.mark.parametrize("permission", ["WRITE", "MAINTAIN", "ADMIN"])
def test_write_access_or_more_may_propose(checkout: Checkout, gh: Gh, permission: str) -> None:
    gh.permission = permission

    def apply() -> None:
        _ = (checkout.work / "README.md").write_text(permission)

    url = GitCLI().propose_here(checkout.work, f"update/{permission}", "t", "b", apply)
    assert url.endswith("/pull/7")


def test_an_access_answer_that_does_not_parse_fails_loudly(gh: Gh) -> None:
    gh.permission = "OWNER"
    with pytest.raises(CliError, match="answer about your access was not understood"):
        _ = GitCLI().propose("acme/repo", "promote/x", "t", "b", lambda c: None)


def test_a_missing_gh_says_how_to_install_it(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(CliError, match="`gh` is not on the PATH"):
        _ = GitCLI().propose("acme/repo", "b", "t", "body", lambda clone: None)

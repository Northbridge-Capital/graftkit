"""``GhPublisher`` against real git: a bare remote, a checkout, and a fake ``gh`` script."""

from __future__ import annotations

import shutil
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
from cli_interview_kit import CliError

from graftkit._core.skills.publish import GhPublisher

from builders import git

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the fake gh is a shell script")


class Checkout:
    """A bare remote and a clone of it with one commit, its ``main`` pushed."""

    def __init__(self, folder: Path) -> None:
        self.remote = folder / "remote.git"
        self.work = folder / "work"
        _ = git("init", "--bare", "-b", "main", str(self.remote), cwd=folder)
        _ = git("clone", str(self.remote), str(self.work), cwd=folder)
        _ = (self.work / ".gitignore").write_text(".claude/\n")
        _ = (self.work / "README.md").write_text("x")
        _ = git("add", "-A", cwd=self.work)
        _ = git("commit", "-m", "init", cwd=self.work)
        _ = git("push", "origin", "HEAD:main", cwd=self.work)

    def branch(self) -> str:
        return git("rev-parse", "--abbrev-ref", "HEAD", cwd=self.work).strip()


@pytest.fixture
def checkout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Checkout:
    for name, value in (("NAME", "t"), ("EMAIL", "t@example.com")):
        monkeypatch.setenv(f"GIT_AUTHOR_{name}", value)
        monkeypatch.setenv(f"GIT_COMMITTER_{name}", value)
    return Checkout(tmp_path)


@pytest.fixture
def fake_gh(
    checkout: Checkout, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Callable[[str | None], None]:
    """Put a fake ``gh`` on the PATH that clones the remote and prints a pull request URL."""
    gh = tmp_path / "gh"
    _ = gh.write_text(
        "#!/bin/sh\n"
        f'if [ "$1 $2" = "repo clone" ]; then exec git clone "{checkout.remote}" "$4"; fi\n'
        'if [ "$1 $2" = "repo view" ]; then\n'
        '  echo "{\\"nameWithOwner\\": \\"acme/repo\\", '
        '\\"viewerPermission\\": \\"${FAKE_PERMISSION:-WRITE}\\"}"; exit 0\n'
        "fi\n"
        'echo "https://github.com/acme/repo/pull/7"\n'
    )
    gh.chmod(0o755)
    real = shutil.which

    def use(found: str | None = str(gh)) -> None:
        monkeypatch.setattr(shutil, "which", lambda n: found if n == "gh" else real(n))

    use()
    return use


def test_propose_clones_changes_pushes_and_opens(
    checkout: Checkout, fake_gh: Callable[[str | None], None]
) -> None:
    def change(clone: Path) -> None:
        _ = (clone / "new.md").write_text("new")

    url = GhPublisher().propose("acme/repo", "promote/x", "Add x", "body", change)
    assert url == "https://github.com/acme/repo/pull/7"
    assert "promote/x" in git("ls-remote", "--heads", str(checkout.remote), cwd=checkout.work)
    fake_gh(None)
    with pytest.raises(CliError, match="not on the PATH"):
        _ = GhPublisher().propose("acme/repo", "b", "t", "body", change)


@pytest.mark.usefixtures("fake_gh")
def test_propose_here_stages_everything_the_change_wrote(checkout: Checkout) -> None:
    def apply() -> None:
        (checkout.work / ".claude").mkdir()  # ignored by .gitignore, still part of the change
        _ = (checkout.work / ".claude" / "x").write_text("ignored")
        _ = (checkout.work / "README.md").write_text("changed")

    url = GhPublisher().propose_here(checkout.work, "update/y", "Update", "body", apply)
    assert url.endswith("/pull/7")
    assert "update/y" in git("ls-remote", "--heads", str(checkout.remote), cwd=checkout.work)


@pytest.mark.usefixtures("fake_gh")
def test_propose_here_needs_a_clean_checkout(checkout: Checkout, tmp_path: Path) -> None:
    _ = (checkout.work / "README.md").write_text("dirty")
    with pytest.raises(CliError, match="uncommitted changes"):
        _ = GhPublisher().propose_here(checkout.work, "update/z", "t", "b", lambda: None)
    with pytest.raises(CliError, match="`git status` failed"):
        _ = GhPublisher().propose_here(tmp_path, "b", "t", "b", lambda: None)


@pytest.mark.usefixtures("fake_gh")
def test_untracked_files_count_even_when_git_hides_them(checkout: Checkout) -> None:
    _ = git("config", "status.showUntrackedFiles", "no", cwd=checkout.work)
    mine = checkout.work / "mine.txt"
    _ = mine.write_text("the user's")
    with pytest.raises(CliError, match="uncommitted changes"):
        _ = GhPublisher().propose_here(checkout.work, "update/z", "t", "b", lambda: None)
    assert mine.read_text() == "the user's"


@pytest.mark.usefixtures("fake_gh")
def test_a_failed_change_leaves_the_checkout_as_it_was(checkout: Checkout) -> None:
    def broken() -> None:
        _ = (checkout.work / "README.md").write_text("half done")
        _ = (checkout.work / "new.md").write_text("new")
        raise CliError("resolution failed")

    with pytest.raises(CliError, match="resolution failed"):
        _ = GhPublisher().propose_here(checkout.work, "update/x", "t", "b", broken)
    assert checkout.branch() == "main"
    assert git("status", "--porcelain", cwd=checkout.work) == ""
    assert "update/x" not in git("branch", cwd=checkout.work)


@pytest.mark.usefixtures("fake_gh")
def test_proposing_without_write_access_fails_before_anything_is_written(
    checkout: Checkout, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_PERMISSION", "READ")
    applied: list[str] = []
    message = r"has READ access to acme/repo; opening a pull request there needs WRITE"
    with pytest.raises(CliError, match=message):
        _ = GhPublisher().propose("acme/repo", "promote/x", "t", "b", lambda c: applied.append("x"))
    with pytest.raises(CliError, match=message):
        _ = GhPublisher().propose_here(
            checkout.work, "update/x", "t", "b", lambda: applied.append("x")
        )
    assert applied == []
    assert checkout.branch() == "main"
    assert "update/x" not in git("branch", cwd=checkout.work)


@pytest.mark.usefixtures("fake_gh")
@pytest.mark.parametrize("permission", ["WRITE", "MAINTAIN", "ADMIN"])
def test_write_access_or_more_may_propose(
    checkout: Checkout, monkeypatch: pytest.MonkeyPatch, permission: str
) -> None:
    monkeypatch.setenv("FAKE_PERMISSION", permission)

    def apply() -> None:
        _ = (checkout.work / "README.md").write_text(permission)

    url = GhPublisher().propose_here(checkout.work, f"update/{permission}", "t", "b", apply)
    assert url.endswith("/pull/7")


@pytest.mark.usefixtures("fake_gh")
def test_an_access_answer_that_does_not_parse_fails_loudly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FAKE_PERMISSION", "OWNER")
    with pytest.raises(CliError, match="answer about your access was not understood"):
        _ = GhPublisher().propose("acme/repo", "promote/x", "t", "b", lambda c: None)

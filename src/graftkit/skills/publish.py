"""Opening pull requests, through git and the GitHub CLI.

``promote`` proposes a change to the content repository and ``update --pr`` proposes the
update of the current one. Both go through a ``Publisher``; ``GhPublisher`` uses ``git`` and
``gh``, so authentication is ``gh``'s, as everywhere else. Tests use a fake.
"""

from __future__ import annotations

import contextlib
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Protocol, runtime_checkable

from cli_interview_kit import CliError

from graftkit.skills.fetch import GH_INSTALL

_TIMEOUT_SECONDS = 600  # a clone or push of a large repository can take minutes


# Runtime-checkable because ``Context`` holds one: pydantic validates the field with isinstance.
@runtime_checkable
class Publisher(Protocol):
    """What the commands need to open pull requests."""

    def propose(
        self, repository: str, branch: str, title: str, body: str, change: Callable[[Path], None]
    ) -> str:
        """Apply a change to a fresh clone and open a pull request; return its URL."""
        ...

    def propose_here(
        self, root: Path, branch: str, title: str, body: str, apply: Callable[[], None]
    ) -> str:
        """Run ``apply`` on a new branch of a clean checkout, propose it, and return the PR URL."""
        ...


class GhPublisher:
    """A ``Publisher`` over ``git`` and ``gh``."""

    def propose(
        self, repository: str, branch: str, title: str, body: str, change: Callable[[Path], None]
    ) -> str:
        """Clone a repository, apply a change on a new branch, push it and open a pull request."""
        with tempfile.TemporaryDirectory(prefix="graftkit-") as folder:
            clone = Path(folder) / "repository"
            _ = _run("gh", "repo", "clone", repository, str(clone), "--", "--depth", "1")
            _ = _run("git", "switch", "-c", branch, cwd=clone)
            change(clone)
            _ = _run("git", "add", "-A", cwd=clone)
            return self._commit_push_open(clone, repository, branch, title, body)

    # The checkout must be clean, so everything ``apply`` changes is the proposal: it is staged as a
    # whole, ignored files excepted. If anything fails, the checkout is put back on its original
    # branch, unchanged, and the new branch is deleted.
    def propose_here(
        self, root: Path, branch: str, title: str, body: str, apply: Callable[[], None]
    ) -> str:
        """Apply a change in the current checkout on a new branch and open a pull request."""
        # Untracked files count, whatever status.showUntrackedFiles says: a failed change is
        # rolled back with `git clean`, which must find nothing of the user's to delete.
        if _run("git", "status", "--porcelain", "--untracked-files=all", cwd=root).strip():
            raise CliError("The checkout has uncommitted changes; commit or stash them first.")
        original = _run("git", "rev-parse", "--abbrev-ref", "HEAD", cwd=root).strip()
        _ = _run("git", "switch", "-c", branch, cwd=root)
        try:
            apply()
            _ = _run("git", "add", "-A", cwd=root)
            return self._commit_push_open(root, None, branch, title, body)
        except (CliError, OSError):
            _restore(root, original, branch)
            raise

    def _commit_push_open(
        self, folder: Path, repository: str | None, branch: str, title: str, body: str
    ) -> str:
        """Commit what is staged, push the branch and open a pull request."""
        _ = _run("git", "commit", "-m", title, cwd=folder)
        _ = _run("git", "push", "-u", "origin", branch, cwd=folder)
        target = ["--repo", repository] if repository else []
        url = _run(
            "gh",
            "pr",
            "create",
            *target,
            "--head",
            branch,
            "--title",
            title,
            "--body",
            body,
            cwd=folder,
        )
        return url.strip().splitlines()[-1] if url.strip() else ""


# The checkout was clean before the change, so discarding every change and every untracked,
# unignored file only undoes the change. Each step is best effort: a cleanup failure must not hide
# the error that caused it.
def _restore(root: Path, original: str, branch: str) -> None:
    """Put a checkout back on its original branch, unchanged, and delete the new branch."""
    for args in (
        ("reset", "-q", "--hard"),
        ("clean", "-fdq"),
        ("switch", "-q", original),
        ("branch", "-q", "-D", branch),
    ):
        with contextlib.suppress(CliError):
            _ = _run("git", *args, cwd=root)


def _run(program: str, *args: str, cwd: Path | None = None) -> str:
    """Run git or gh, returning its output, or fail with its message."""
    path = shutil.which(program)
    if path is None:
        hint = GH_INSTALL if program == "gh" else "Install git."
        raise CliError(f"`{program}` is not on the PATH. {hint}")
    try:
        result = subprocess.run(  # noqa: S603 -- a resolved path, arguments from code
            [path, *args],
            capture_output=True,
            text=True,
            check=False,
            cwd=cwd,
            timeout=_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise CliError(f"`{program} {args[0]}` did not run: {error}.") from error
    if result.returncode != 0:
        message = (result.stderr or result.stdout).strip() or "no output"
        raise CliError(f"`{program} {args[0]}` failed: {message}")
    return result.stdout

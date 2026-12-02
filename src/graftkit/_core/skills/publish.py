"""Opening pull requests through git and the GitHub CLI, for ``promote`` and ``update --pr``."""

from __future__ import annotations

import contextlib
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Protocol, runtime_checkable

from cli_interview_kit import CliError
from pydantic import Field, ValidationError

from graftkit._core.errors import one_line
from graftkit._core.github import Permission
from graftkit._core.models import FrozenModel
from graftkit._core.process import run_program

_WRITERS: frozenset[Permission | None] = frozenset({"ADMIN", "MAINTAIN", "WRITE"})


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
        _require_write(repository)
        with tempfile.TemporaryDirectory(prefix="graftkit-") as folder:
            clone = Path(folder) / "repository"
            _ = run_program("gh", "repo", "clone", repository, str(clone), "--", "--depth", "1")
            _ = run_program("git", "switch", "-c", branch, cwd=clone)
            change(clone)
            _ = run_program("git", "add", "-A", cwd=clone)
            return self._commit_push_open(clone, repository, branch, title, body)

    def propose_here(
        self, root: Path, branch: str, title: str, body: str, apply: Callable[[], None]
    ) -> str:
        """Apply a change in the current checkout on a new branch and open a pull request."""
        # Untracked files count whatever git's config says, so a rollback's `git clean` spares them.
        if run_program("git", "status", "--porcelain", "--untracked-files=all", cwd=root).strip():
            raise CliError("The checkout has uncommitted changes; commit or stash them first.")
        _require_write(None, cwd=root)
        original = run_program("git", "rev-parse", "--abbrev-ref", "HEAD", cwd=root).strip()
        _ = run_program("git", "switch", "-c", branch, cwd=root)
        try:
            apply()
            _ = run_program("git", "add", "-A", cwd=root)
            return self._commit_push_open(root, None, branch, title, body)
        except (CliError, OSError):
            _restore(root, original, branch)
            raise

    def _commit_push_open(
        self, folder: Path, repository: str | None, branch: str, title: str, body: str
    ) -> str:
        """Commit what is staged, push the branch and open a pull request."""
        _ = run_program("git", "commit", "-m", title, cwd=folder)
        _ = run_program("git", "push", "-u", "origin", branch, cwd=folder)
        target = ["--repo", repository] if repository else []
        url = run_program(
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


class _Access(FrozenModel):
    """What ``gh repo view`` says about the person's access to a repository."""

    repository: str = Field(alias="nameWithOwner", description="``owner/name``.")
    permission: Permission | None = Field(
        alias="viewerPermission", description="The person's access, if GitHub says."
    )


# Without a repository, ``gh`` resolves the one the checkout in ``cwd`` belongs to.
def _require_write(repository: str | None, cwd: Path | None = None) -> None:
    """Fail, before anything is written, unless the person may push to the repository."""
    named = [repository] if repository else []
    fields = "nameWithOwner,viewerPermission"
    raw = run_program("gh", "repo", "view", *named, "--json", fields, cwd=cwd)
    try:
        access = _Access.model_validate_json(raw)
    except ValidationError as error:
        raise CliError(
            f"GitHub's answer about your access was not understood: {one_line(error)}."
        ) from error
    if access.permission not in _WRITERS:
        raise CliError(
            f"Your `gh` login has {access.permission or 'no'} access to {access.repository}; "
            "opening a pull request there needs WRITE. Ask whoever manages its access."
        )


# Best effort: a cleanup failure must not hide the error that caused it.
def _restore(root: Path, original: str, branch: str) -> None:
    """Put a checkout back on its original branch, unchanged, and delete the new branch."""
    for args in (
        ("reset", "-q", "--hard"),
        ("clean", "-fdq"),
        ("switch", "-q", original),
        ("branch", "-q", "-D", branch),
    ):
        with contextlib.suppress(CliError):
            _ = run_program("git", *args, cwd=root)

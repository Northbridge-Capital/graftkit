"""Changing checkouts through git and the GitHub CLI: clones, fast-forwards and pull requests."""

from __future__ import annotations

import contextlib
import tempfile
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Protocol, runtime_checkable

from cli_interview_kit import CliError
from pydantic import Field, ValidationError

from graftkit._core.errors import one_line
from graftkit._core.github import Permission, json_fields
from graftkit._core.models import FrozenModel
from graftkit._core.process import run_program

_WRITERS: frozenset[Permission] = frozenset({"ADMIN", "MAINTAIN", "WRITE"})


# Runtime-checkable because ``Context`` holds one: pydantic validates the field with isinstance.
@runtime_checkable
class Git(Protocol):
    """What the commands need from git and ``gh`` to change checkouts and open pull requests."""

    def clone(self, repository: str, folder: Path, config: Mapping[str, str]) -> None:
        """Clone ``owner/name`` into a new folder, with ``config`` set by the clone itself."""
        ...

    def origin(self, folder: Path) -> str | None:
        """Return a clone's ``origin`` URL as configured, or None if it has none."""
        ...

    def branch(self, folder: Path) -> str:
        """Return the branch a clone has checked out."""
        ...

    def is_clean(self, folder: Path) -> bool:
        """Whether a clone has no changes, untracked files included."""
        ...

    def fast_forward(self, folder: Path) -> bool:
        """Fast-forward a clone's branch from its remote; return whether it moved."""
        ...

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


class GitCLI:
    """A ``Git`` over the ``git`` and ``gh`` programs."""

    def clone(self, repository: str, folder: Path, config: Mapping[str, str]) -> None:
        """Clone with ``gh repo clone``, passing ``config`` to ``git clone``."""
        flags = [f"--config={key}={value}" for key, value in config.items()]
        _ = _run("gh", "repo", "clone", repository, str(folder), "--", *flags)

    def origin(self, folder: Path) -> str | None:
        """Return ``remote.origin.url`` as set; ``git remote get-url`` applies ``insteadOf``."""
        try:
            return _run("git", "config", "--get", "remote.origin.url", cwd=folder).strip()
        except CliError:
            return None

    def branch(self, folder: Path) -> str:
        """Return the checked-out branch, ``HEAD`` when detached."""
        return _run("git", "rev-parse", "--abbrev-ref", "HEAD", cwd=folder).strip()

    def is_clean(self, folder: Path) -> bool:
        """Whether ``git status`` lists nothing, untracked files counted whatever git's config."""
        return not _run("git", "status", "--porcelain", "--untracked-files=all", cwd=folder).strip()

    def fast_forward(self, folder: Path) -> bool:
        """Pull with ``--ff-only`` and compare ``HEAD`` before and after."""
        before = _run("git", "rev-parse", "HEAD", cwd=folder)
        _ = _run("git", "pull", "--ff-only", "--quiet", cwd=folder)
        return _run("git", "rev-parse", "HEAD", cwd=folder) != before

    def propose(
        self, repository: str, branch: str, title: str, body: str, change: Callable[[Path], None]
    ) -> str:
        """Clone a repository, apply a change on a new branch, push it and open a pull request."""
        _require_write(repository)
        with tempfile.TemporaryDirectory(prefix="graftkit-") as folder:
            clone = Path(folder) / "repository"
            _ = _run("gh", "repo", "clone", repository, str(clone), "--", "--depth", "1")
            _ = _run("git", "switch", "-c", branch, cwd=clone)
            change(clone)
            _ = _run("git", "add", "-A", cwd=clone)
            return _commit_push_open(clone, repository, branch, title, body)

    def propose_here(
        self, root: Path, branch: str, title: str, body: str, apply: Callable[[], None]
    ) -> str:
        """Apply a change in the current checkout on a new branch and open a pull request."""
        # A rollback's ``git clean`` must never take the person's untracked files with it.
        if not self.is_clean(root):
            raise CliError("The checkout has uncommitted changes; commit or stash them first.")
        _require_write(None, cwd=root)
        original = self.branch(root)
        _ = _run("git", "switch", "-c", branch, cwd=root)
        try:
            apply()
            _ = _run("git", "add", "-A", cwd=root)
            return _commit_push_open(root, None, branch, title, body)
        except (CliError, OSError):
            _restore(root, original, branch)
            raise


def refuse_unless_writer(permission: Permission | None, repository: str) -> None:
    """Fail unless a permission lets the person open a pull request in the repository."""
    if permission not in _WRITERS:
        raise CliError(
            f"Your `gh` login has {permission or 'no'} access to {repository}; "
            "opening a pull request there needs WRITE. Ask whoever manages its access."
        )


def _run(program: str, *args: str, cwd: Path | None = None) -> str:
    """Run git or gh and return its output as text."""
    return run_program(program, *args, cwd=cwd).decode(errors="replace")


def _commit_push_open(
    folder: Path, repository: str | None, branch: str, title: str, body: str
) -> str:
    """Commit what is staged, push the branch and open a pull request; return its URL."""
    _ = _run("git", "commit", "-m", title, cwd=folder)
    _ = _run("git", "push", "-u", "origin", branch, cwd=folder)
    target = ["--repo", repository] if repository else []
    created = ["pr", "create", *target, "--head", branch, "--title", title, "--body", body]
    url = _run("gh", *created, cwd=folder).strip()
    return url.splitlines()[-1] if url else ""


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
    raw = _run("gh", "repo", "view", *named, "--json", json_fields(_Access), cwd=cwd)
    try:
        access = _Access.model_validate_json(raw)
    except ValidationError as error:
        raise CliError(
            f"GitHub's answer about your access was not understood: {one_line(error)}."
        ) from error
    refuse_unless_writer(access.permission, access.repository)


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
            _ = _run("git", *args, cwd=root)

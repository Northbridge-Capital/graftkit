"""The org workflow: the repositories of the person's GitHub organisation, as they can see them."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

from cli_interview_kit import CliError
from pydantic import Field

from graftkit._core.extension import RESERVED
from graftkit._core.git import Git
from graftkit._core.github import CodeMatch, Fetcher, Repository, RepositorySnapshot
from graftkit._core.identity import CONFIG_FILE
from graftkit._core.models import FrozenModel
from graftkit._core.readme import for_agents
from graftkit._core.settings import Settings
from graftkit._core.skills.generate import SkillCommand, skill_commands


class RepositoryEntry(FrozenModel):
    """One repository in the map: what it is, what it offers others, and its commands."""

    repository: Repository = Field(description="What GitHub says about it.")
    for_agents: str | None = Field(description="Its README's For agents section, if any.")
    commands: tuple[SkillCommand, ...] = Field(
        description=(
            "Its own graftkit commands, from its generated skill, without the core's, which are "
            "the same in every root; empty if it is not a root or adds none."
        )
    )


class OrgMap(FrozenModel):
    """The map of an organisation, as one person's access shows it."""

    organisation: str = Field(description="The organisation the map covers.")
    repositories: tuple[RepositoryEntry, ...] = Field(
        description="Its visible repositories that are not archived, by name."
    )


Step = Callable[[int, int, str], None]
"""Called before each repository with its 1-based index, the total, and its name."""


class Skipped(FrozenModel):
    """A clone ``org sync`` left as it was, and why."""

    name: str = Field(description="The repository.")
    reason: str = Field(description="Why it was not fast-forwarded.")


class CloneReport(FrozenModel):
    """What ``org clone`` did in the folder, up to the failure that stopped it, if one did."""

    cloned: tuple[str, ...] = Field(description="The repositories it cloned.")
    present: tuple[str, ...] = Field(description="The ones the folder already held.")
    failed: Skipped | None = Field(
        default=None, description="The clone that failed and stopped it, and why; None if none."
    )


class SyncReport(FrozenModel):
    """What ``org sync`` did in the folder."""

    updated: tuple[str, ...] = Field(description="The clones it fast-forwarded.")
    current: tuple[str, ...] = Field(description="The clones that were already up to date.")
    skipped: tuple[Skipped, ...] = Field(description="The clones it left alone, and why.")
    missing: tuple[str, ...] = Field(description="The repositories the folder has no clone of.")


def repositories(organisation: str, github: Fetcher) -> tuple[Repository, ...]:
    """Return an organisation's repositories the person can see."""
    found = github.organisation_repositories(organisation, files=False)
    return tuple(snapshot.repository for snapshot in found)


def org_map(organisation: str, github: Fetcher) -> OrgMap:
    """Return the map of an organisation's repositories the person can see."""
    found = github.organisation_repositories(organisation, files=True)
    active = (snapshot for snapshot in found if not snapshot.repository.archived)
    return OrgMap(organisation=organisation, repositories=tuple(_entry(s) for s in active))


def search(
    organisation: str, github: Fetcher, query: str, repository: str | None, limit: int
) -> tuple[CodeMatch, ...]:
    """Return the files of an organisation, or one of its repositories, matching a query."""
    return github.search_code(organisation, query, repository, limit)


def clone(
    settings: Settings, organisation: str, github: Fetcher, git: Git, into: Path, step: Step
) -> CloneReport:
    """Clone every visible, non-archived repository missing from a folder, with the identity."""
    identity = {"user.name": settings.git_name, "user.email": settings.git_email}
    # Set by the clone itself, so a clone never exists without the identity.
    config = {key: value for key, value in identity.items() if value is not None}
    active = _active(organisation, github)
    cloned: list[str] = []
    present: list[str] = []
    failed: Skipped | None = None
    for index, repository in enumerate(active, 1):
        step(index, len(active), repository.name)
        folder = into / repository.name
        if folder.exists():
            present.append(repository.name)
            continue
        try:
            git.clone(f"{organisation}/{repository.name}", folder, config)
        except CliError as error:
            failed = Skipped(name=repository.name, reason=" ".join(str(error).split()))
            break
        cloned.append(repository.name)
    return CloneReport(cloned=tuple(cloned), present=tuple(present), failed=failed)


def sync(organisation: str, github: Fetcher, git: Git, into: Path, step: Step) -> SyncReport:
    """Fast-forward every clean clone in a folder; report the ones left alone, and why."""
    active = _active(organisation, github)
    updated: list[str] = []
    current: list[str] = []
    skipped: list[Skipped] = []
    missing: list[str] = []
    for index, repository in enumerate(active, 1):
        step(index, len(active), repository.name)
        folder = into / repository.name
        if not folder.exists():
            missing.append(repository.name)
            continue
        try:
            moved = _fast_forward(
                git, folder, f"{organisation}/{repository.name}", repository.branch
            )
        except CliError as error:
            skipped.append(Skipped(name=repository.name, reason=" ".join(str(error).split())))
            continue
        (updated if moved else current).append(repository.name)
    return SyncReport(
        updated=tuple(updated),
        current=tuple(current),
        skipped=tuple(skipped),
        missing=tuple(missing),
    )


def clones_folder(into: Path, organisation: str) -> Path:
    """Return the folder for the clones, or fail if it is in a checkout or a root."""
    folder = into.resolve()
    for parent in (folder, *folder.parents):
        if (parent / ".git").exists() or (parent / CONFIG_FILE).is_file():
            where = "is a repository" if parent == folder else f"is inside {parent}, a repository"
            raise CliError(
                f"{folder} {where}, so the clones would nest in it. "
                f"Keep them in a folder of their own: `--into ~/code/{organisation}`."
            )
    return folder


def _active(organisation: str, github: Fetcher) -> tuple[Repository, ...]:
    """Return an organisation's visible repositories that are not archived."""
    return tuple(r for r in repositories(organisation, github) if not r.archived)


def _fast_forward(git: Git, folder: Path, source: str, branch: str | None) -> bool:
    """Fast-forward a clean clone of ``owner/name`` on its default branch, or fail with why not."""
    if not (folder / ".git").exists():
        raise CliError("not a git clone")
    if branch is None:
        raise CliError("the repository is empty on GitHub")
    origin = git.origin(folder)
    if origin is None:
        raise CliError("it has no origin")
    # Any URL form ending in ``owner/name``: https, ssh, with or without ``.git``.
    if not re.search(rf"[:/]{re.escape(source)}(\.git)?/?$", origin, re.IGNORECASE):
        raise CliError(f"its origin is {origin}, not {source}")
    if git.branch(folder) != branch:
        raise CliError(f"not on {branch}")
    # Untracked files count too, so a pull never mixes into work in progress.
    if not git.is_clean(folder):
        raise CliError("local changes")
    return git.fast_forward(folder)


def _entry(snapshot: RepositorySnapshot) -> RepositoryEntry:
    """Return a repository's map entry, from its metadata, README and generated skill."""
    return RepositoryEntry(
        repository=snapshot.repository,
        for_agents=for_agents(snapshot.readme) if snapshot.readme else None,
        commands=_own(skill_commands(snapshot.skill)) if snapshot.skill else (),
    )


def _own(commands: tuple[SkillCommand, ...]) -> tuple[SkillCommand, ...]:
    """Return the commands a repository adds, leaving out the core's."""
    return tuple(c for c in commands if c.command.split()[1] not in RESERVED)

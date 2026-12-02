"""The org workflow: the repositories of the person's GitHub organisation, as they can see them."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from cli_interview_kit import CliError
from pydantic import Field

from graftkit._core.github import CodeMatch, Fetcher, Repository, RepositorySnapshot
from graftkit._core.models import FrozenModel
from graftkit._core.process import run_program
from graftkit._core.readme import for_agents
from graftkit._core.settings import Settings
from graftkit._core.skills.generate import SkillCommand, skill_commands

SEARCH_LIMIT = 30
"""How many files ``org search`` returns unless told otherwise; ``gh search code``'s default."""


class RepositoryEntry(Repository):
    """One repository in the map: what it is, what it offers others, and its commands."""

    for_agents: str | None = Field(description="Its README's For agents section, if any.")
    commands: tuple[SkillCommand, ...] = Field(
        description="Its graftkit commands, from its generated skill; empty if it is not a root."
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
    """What ``org clone`` did in the folder."""

    cloned: tuple[str, ...] = Field(description="The repositories it cloned.")
    present: tuple[str, ...] = Field(description="The ones the folder already held.")


class SyncReport(FrozenModel):
    """What ``org sync`` did in the folder."""

    updated: tuple[str, ...] = Field(description="The clones it fast-forwarded.")
    current: tuple[str, ...] = Field(description="The clones that were already up to date.")
    skipped: tuple[Skipped, ...] = Field(description="The clones it left alone, and why.")
    missing: tuple[str, ...] = Field(description="The repositories the folder has no clone of.")


def repositories(settings: Settings, github: Fetcher) -> tuple[RepositorySnapshot, ...]:
    """Return the repositories of the configured organisation the person can see."""
    return github.organisation_repositories(settings.require("organisation"))


def org_map(settings: Settings, github: Fetcher) -> OrgMap:
    """Return the map of the configured organisation's repositories the person can see."""
    return OrgMap(
        organisation=settings.require("organisation"),
        repositories=tuple(_entry(repository) for repository in _active(settings, github)),
    )


def search(
    settings: Settings, github: Fetcher, query: str, repository: str | None, limit: int | None
) -> tuple[CodeMatch, ...]:
    """Return the files of the configured organisation, or one repository, matching a query."""
    organisation = settings.require("organisation")
    return github.search_code(organisation, query, repository, limit or SEARCH_LIMIT)


def clone(settings: Settings, github: Fetcher, into: Path, step: Step) -> CloneReport:
    """Clone every visible, non-archived repository missing from a folder, with the identity."""
    organisation = settings.require("organisation")
    identity = {"user.name": settings.git_name, "user.email": settings.git_email}
    active = _active(settings, github)
    cloned: list[str] = []
    present: list[str] = []
    for index, repository in enumerate(active, 1):
        step(index, len(active), repository.name)
        folder = into / repository.name
        if folder.exists():
            present.append(repository.name)
            continue
        _ = run_program("gh", "repo", "clone", f"{organisation}/{repository.name}", str(folder))
        for key, value in identity.items():
            if value is not None:
                _ = run_program("git", "config", key, value, cwd=folder)
        cloned.append(repository.name)
    return CloneReport(cloned=tuple(cloned), present=tuple(present))


def sync(settings: Settings, github: Fetcher, into: Path, step: Step) -> SyncReport:
    """Fast-forward every clean clone in a folder; report the ones left alone, and why."""
    active = _active(settings, github)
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
            moved = _fast_forward(folder, empty=repository.commit is None)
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


def _active(settings: Settings, github: Fetcher) -> tuple[RepositorySnapshot, ...]:
    """Return the visible repositories that are not archived."""
    return tuple(r for r in repositories(settings, github) if not r.archived)


def _fast_forward(folder: Path, *, empty: bool) -> bool:
    """Fast-forward a clean clone; return whether it moved, or fail with why it cannot."""
    if not (folder / ".git").exists():
        raise CliError("not a git clone")
    if empty:
        raise CliError("the repository is empty on GitHub")
    # Untracked files count too, so a pull never mixes into work in progress.
    if run_program("git", "status", "--porcelain", "--untracked-files=all", cwd=folder).strip():
        raise CliError("local changes")
    before = run_program("git", "rev-parse", "HEAD", cwd=folder)
    _ = run_program("git", "pull", "--ff-only", "--quiet", cwd=folder)
    return run_program("git", "rev-parse", "HEAD", cwd=folder) != before


def _entry(repository: RepositorySnapshot) -> RepositoryEntry:
    """Return a repository's map entry, from its metadata, README and generated skill."""
    return RepositoryEntry.model_validate(
        {
            **repository.model_dump(include=set(Repository.model_fields)),
            "for_agents": for_agents(repository.readme) if repository.readme else None,
            "commands": skill_commands(repository.skill) if repository.skill else (),
        }
    )

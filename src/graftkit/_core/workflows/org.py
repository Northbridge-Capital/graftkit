"""The org workflow: the repositories of the person's GitHub organisation, as they can see them."""

from __future__ import annotations

from pydantic import Field

from graftkit._core.github import CodeMatch, Fetcher, Repository, RepositorySnapshot
from graftkit._core.models import FrozenModel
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


def repositories(settings: Settings, github: Fetcher) -> tuple[RepositorySnapshot, ...]:
    """Return the repositories of the configured organisation the person can see."""
    return github.organisation_repositories(settings.require("organisation"))


def org_map(settings: Settings, github: Fetcher) -> OrgMap:
    """Return the map of the configured organisation's repositories the person can see."""
    return OrgMap(
        organisation=settings.require("organisation"),
        repositories=tuple(
            _entry(repository)
            for repository in repositories(settings, github)
            if not repository.archived
        ),
    )


def search(
    settings: Settings, github: Fetcher, query: str, repository: str | None, limit: int | None
) -> tuple[CodeMatch, ...]:
    """Return the files of the configured organisation, or one repository, matching a query."""
    organisation = settings.require("organisation")
    return github.search_code(organisation, query, repository, limit or SEARCH_LIMIT)


def _entry(repository: RepositorySnapshot) -> RepositoryEntry:
    """Return a repository's map entry, from its metadata, README and generated skill."""
    return RepositoryEntry.model_validate(
        {
            **repository.model_dump(include=set(Repository.model_fields)),
            "for_agents": for_agents(repository.readme) if repository.readme else None,
            "commands": skill_commands(repository.skill) if repository.skill else (),
        }
    )

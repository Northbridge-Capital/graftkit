"""The org workflow: the repositories of the person's GitHub organisation, as they can see them."""

from __future__ import annotations

from graftkit._core.github import Fetcher, RepositorySnapshot
from graftkit._core.settings import Settings


def repositories(settings: Settings, github: Fetcher) -> tuple[RepositorySnapshot, ...]:
    """Return the repositories of the configured organisation the person can see."""
    return github.organisation_repositories(settings.require("organisation"))

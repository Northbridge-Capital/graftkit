"""``graftkit.lock``: what the skills commands installed, and from where.

The lock is the record that makes the tool safe: it deletes or rewrites only the skills a
lock entry owns. It also records a fingerprint of the ``[skills.sources]`` table it was
written for, so a stale lock is noticed without asking GitHub anything.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from cli_interview_kit import CliError
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from graftkit import identity
from graftkit.config import SkillsConfig
from graftkit.skills.generate import GENERATED

LOCK_VERSION = 1


class LockedSource(BaseModel):
    """One source's installed skills."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    repository: str = Field(description="The repository as ``owner/name``.")
    tag: str = Field(description="The release tag, a label only.")
    commit: str = Field(description="The commit the files came from.")
    pinned_by: str | None = Field(
        default=None,
        description=(
            "For a vendor: ``repo`` when this root pins its version, or "
            "``shared@<tag>`` when a content release does."
        ),
    )
    overrides: str | None = Field(
        default=None,
        description=(
            "For a vendor this root pins although a bundle also uses it: the version the "
            "content release reviewed, which this root's pin overrides."
        ),
    )
    skills: dict[str, str] = Field(description="Content hash of each installed skill.")


class Lock(BaseModel):
    """The whole lock file."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    lock_version: int = Field(default=LOCK_VERSION, description="The lock format version.")
    inputs: str = Field(description="Fingerprint of the [skills.sources] table it was made for.")
    sources: dict[str, LockedSource] = Field(description="Installed skills by source name.")
    generated: dict[str, str] = Field(
        default_factory=dict, description="Content hash of each skill the tool generates."
    )

    def owned(self) -> dict[str, str]:
        """Return every skill a source installed, with that source."""
        return {skill: name for name, source in self.sources.items() for skill in source.skills}

    def managed(self) -> dict[str, str]:
        """Return every skill the tool owns, installed or generated, with its origin."""
        return {**self.owned(), **dict.fromkeys(self.generated, GENERATED)}


# Settings (such as ``content_repository``) are deliberately left out: they can differ per machine
# (user config, environment), and a lock must not look stale on a machine that sets them differently
# from the one that wrote it.
def fingerprint(skills: SkillsConfig) -> str:
    """Return the fingerprint of a root's ``[skills.sources]`` table."""
    sources = {name: source.model_dump(mode="json") for name, source in skills.sources.items()}
    canonical = json.dumps(sources, sort_keys=True, separators=(",", ":"))
    return f"sha256:{hashlib.sha256(canonical.encode()).hexdigest()}"


def load_lock(root: Path) -> Lock | None:
    """Read the root's lock."""
    path = root / identity.LOCK_FILE
    if not path.is_file():
        return None
    try:
        lock = Lock.model_validate_json(path.read_bytes())
    except ValidationError as error:
        raise CliError(
            f"{identity.LOCK_FILE} is not valid; restore it from git: {error}."
        ) from error
    if lock.lock_version != LOCK_VERSION:
        raise CliError(
            f"{identity.LOCK_FILE} has format {lock.lock_version}; this CLI reads {LOCK_VERSION}."
        )
    return lock


def save_lock(root: Path, lock: Lock | None) -> None:
    """Write the root's lock, or delete it when nothing is installed."""
    path = root / identity.LOCK_FILE
    if lock is None or not (lock.sources or lock.generated):
        path.unlink(missing_ok=True)
        return
    _ = path.write_text(lock.model_dump_json(indent=2) + "\n", encoding="utf-8")

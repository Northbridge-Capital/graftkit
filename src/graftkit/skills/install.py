"""Putting resolved skills on disk, and checking what is on disk against the lock.

Ownership rules: only skills a lock entry owns are ever
rewritten or deleted; a folder the lock does not own is a local skill and is never touched;
a managed skill edited by hand is not overwritten without ``force``. Every check runs before
anything is written.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from cli_interview_kit import CliError
from pydantic import BaseModel, ConfigDict, Field

from graftkit.skills.content import content_hash, read_folder, remove_folder, write_folder
from graftkit.skills.harness import CANONICAL_DIR
from graftkit.skills.lock import Lock
from graftkit.skills.resolve import LICENSES_DIR, Resolution


class SkillChange(BaseModel):
    """One change to a managed skill."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["add", "update", "remove"] = Field(description="What happens to the skill.")
    name: str = Field(description="The skill.")
    source: str = Field(description="The source that provides or provided it.")


class Drift(BaseModel):
    """A managed skill that no longer matches its lock entry."""

    model_config = ConfigDict(frozen=True)

    name: str = Field(description="The skill.")
    source: str = Field(description="The source that owns it.")
    state: Literal["missing", "modified"] = Field(description="How it differs.")


def drift(root: Path, lock: Lock | None) -> list[Drift]:
    """Return the managed skills that differ from the lock, offline."""
    if lock is None:
        return []
    found: list[Drift] = []
    for name, source_name in sorted(lock.owned().items()):
        files = read_folder(root / CANONICAL_DIR / name)
        if not files:
            found.append(Drift(name=name, source=source_name, state="missing"))
        elif content_hash(files) != lock.sources[source_name].skills[name]:
            found.append(Drift(name=name, source=source_name, state="modified"))
    return found


def plan_install(
    root: Path, lock: Lock | None, resolution: Resolution, *, force: bool = False
) -> list[SkillChange]:
    """Plan the changes that make the root hold exactly the resolved skills."""
    owned = lock.owned() if lock else {}
    # A local folder identical to the incoming skill is adopted, not a clash: that is how a
    # promoted skill's local copy gives way to the shared release of it.
    clashes = [
        name
        for name, wanted in resolution.skills.items()
        if name not in owned
        and (root / CANONICAL_DIR / name).exists()
        and content_hash(read_folder(root / CANONICAL_DIR / name)) != wanted.hash
    ]
    if clashes:
        described = ", ".join(f"`{n}` ({resolution.skills[n].source})" for n in sorted(clashes))
        raise CliError(
            f"Local skills have the names of source skills: {described}. Rename the local "
            "skills, or exclude the source skills. Nothing was changed."
        )
    edited = [d.name for d in drift(root, lock) if d.state == "modified"]
    changes: list[SkillChange] = []
    for name, wanted in sorted(resolution.skills.items()):
        folder = root / CANONICAL_DIR / name
        if not folder.is_dir():
            changes.append(SkillChange(kind="add", name=name, source=wanted.source))
        elif content_hash(read_folder(folder)) != wanted.hash:
            changes.append(SkillChange(kind="update", name=name, source=wanted.source))
    for name, source_name in sorted(owned.items()):
        if name not in resolution.skills and (root / CANONICAL_DIR / name).exists():
            changes.append(SkillChange(kind="remove", name=name, source=source_name))
    if lost := sorted({c.name for c in changes} & set(edited)) if not force else []:
        raise CliError(
            f"Managed skills were edited by hand: {', '.join(lost)}. Rerun with --force to "
            "replace the edits, or copy the skill under a new name to keep them as a local "
            "skill. Nothing was changed."
        )
    return sorted(changes, key=lambda change: change.name)


def apply_install(
    root: Path, lock: Lock | None, resolution: Resolution, changes: list[SkillChange]
) -> None:
    """Write the planned changes and the vendors' licence files."""
    for change in changes:
        folder = root / CANONICAL_DIR / change.name
        if change.kind == "remove":
            remove_folder(folder)
        else:
            write_folder(folder, resolution.skills[change.name].files)
    previous: set[str] = set(lock.sources) if lock else set()
    for vendor in sorted(previous - set(resolution.legal)):
        remove_folder(root / LICENSES_DIR / vendor)
    for vendor, files in sorted(resolution.legal.items()):
        folder = root / LICENSES_DIR / vendor
        if read_folder(folder) != files:
            write_folder(folder, files)
    licenses = root / LICENSES_DIR
    if licenses.is_dir() and not any(licenses.iterdir()):
        licenses.rmdir()

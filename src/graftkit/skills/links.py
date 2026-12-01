"""Keeping each harness's link folder in step with the canonical skill folder.

A harness that does not read ``CANONICAL_DIR`` gets one relative symbolic link per skill in
its own folder, e.g. ``.claude/skills/<name> -> ../../.agents/skills/<name>``. The tool owns
only links that point into ``CANONICAL_DIR``: anything else in a link folder is reported as
stray and never touched.
"""

from __future__ import annotations

import os
from collections.abc import Iterable
from pathlib import Path
from typing import Literal

from cli_interview_kit import CliError
from pydantic import BaseModel, ConfigDict, Field

from graftkit.skills.harness import CANONICAL_DIR, HARNESSES, LINK_DIRS, HarnessName


class LinkChange(BaseModel):
    """One change to a link folder."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["create", "replace", "remove"] = Field(description="What happens to the link.")
    path: str = Field(description="The link, relative to the root.")
    target: str | None = Field(description="What the link points to afterwards; None if removed.")


class Stray(BaseModel):
    """Something in a link folder the tool does not own."""

    model_config = ConfigDict(frozen=True)

    path: str = Field(description="The entry, relative to the root.")
    reason: str = Field(description="Why it is stray and what to do about it.")


class LinkPlan(BaseModel):
    """What it takes to make every link folder match the canonical skills."""

    model_config = ConfigDict(frozen=True)

    changes: tuple[LinkChange, ...] = Field(description="The changes, in order.")
    strays: tuple[Stray, ...] = Field(description="Entries left alone, to be resolved by hand.")


def skill_names(root: Path) -> list[str]:
    """Return the names of the skill folders under the canonical folder, sorted."""
    canonical = root / CANONICAL_DIR
    if not canonical.is_dir():
        return []
    return sorted(
        entry.name
        for entry in canonical.iterdir()
        if entry.is_dir() and not entry.is_symlink() and not entry.name.startswith(".")
    )


def link_target(link_dir: str, name: str) -> str:
    """Return the relative target of a skill's link in a link folder."""
    depth = len(Path(link_dir).parts)
    return "/".join(("..",) * depth + (*Path(CANONICAL_DIR).parts, name))


def plan_links(root: Path, harnesses: Iterable[HarnessName], names: Iterable[str]) -> LinkPlan:
    """Plan the link changes that make every link folder match the skills."""
    used = {HARNESSES[name].link_dir for name in harnesses}
    wanted = sorted(set(names))
    changes: list[LinkChange] = []
    strays: list[Stray] = []
    canonical = (root / CANONICAL_DIR).resolve()
    for link_dir in LINK_DIRS:
        folder = root / link_dir
        expected = wanted if link_dir in used else []
        if folder.is_symlink():
            strays.append(
                Stray(
                    path=link_dir,
                    reason="The whole folder is a link; replace it with a real folder.",
                )
            )
            continue
        present: set[str] = set()
        if folder.is_dir():
            for entry in sorted(folder.iterdir(), key=lambda entry: entry.name):
                relative = f"{link_dir}/{entry.name}"
                present.add(entry.name)
                if not entry.is_symlink():
                    reason = (
                        f"Blocks the link for skill `{entry.name}`; move it into {CANONICAL_DIR}."
                        if entry.name in expected
                        else f"Not managed; move it into {CANONICAL_DIR} or delete it."
                    )
                    strays.append(Stray(path=relative, reason=reason))
                    continue
                # Windows may report a link's target with the \\?\ prefix; compare without it.
                current = os.readlink(entry).removeprefix("\\\\?\\")
                if not entry.resolve().is_relative_to(canonical):
                    strays.append(
                        Stray(path=relative, reason=f"Links outside {CANONICAL_DIR}: {current}.")
                    )
                elif entry.name not in expected:
                    changes.append(LinkChange(kind="remove", path=relative, target=None))
                elif Path(current).as_posix() != link_target(link_dir, entry.name):
                    target = link_target(link_dir, entry.name)
                    changes.append(LinkChange(kind="replace", path=relative, target=target))
        for name in expected:
            if name not in present:
                target = link_target(link_dir, name)
                changes.append(LinkChange(kind="create", path=f"{link_dir}/{name}", target=target))
    return LinkPlan(changes=tuple(changes), strays=tuple(strays))


def apply_links(root: Path, plan: LinkPlan) -> None:
    """Make the planned link changes."""
    for change in plan.changes:
        path = root / change.path
        if change.kind in ("replace", "remove"):
            path.unlink()
        if change.target is None:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            path.symlink_to(change.target, target_is_directory=True)
        except OSError as error:
            raise CliError(
                f"Cannot create the link {change.path}: {error.strerror}. On Windows, enable "
                "Developer Mode and set `git config core.symlinks true`."
            ) from error

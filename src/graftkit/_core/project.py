"""A root's Python project, and the extension its ``pyproject.toml`` declares.

Read with one TOML parse and no import, so the launcher can decide where a command runs cheaply.
"""

from __future__ import annotations

from pathlib import Path

from cli_interview_kit import CliError
from pydantic import Field

from graftkit._core.identity import CLI_NAME
from graftkit._core.models import FrozenModel
from graftkit._core.tomlfile import read_toml

ENTRY_POINT_GROUP = f"{CLI_NAME}.extensions"
"""The entry point group a repository declares its extension in."""

PROJECT_FILE = "pyproject.toml"
"""The file at a root that declares its Python project."""


class ExtensionEntry(FrozenModel):
    """The extension a root's project declares: which project, and the object to load."""

    project: str = Field(description="The project's ``[project].name``, shown as the extension's.")
    target: str = Field(description="The entry point's object reference, ``module:attribute``.")


def declared_extension(root: Path) -> ExtensionEntry | None:
    """Return the extension the root's ``pyproject.toml`` declares; refuse two, or no name."""
    path = root / PROJECT_FILE
    if not path.is_file():
        return None
    project = read_toml(path).get("project")
    if not isinstance(project, dict):
        return None
    groups = project.get("entry-points")
    declared = groups.get(ENTRY_POINT_GROUP) if isinstance(groups, dict) else None
    if not declared:
        return None
    if len(declared) > 1:
        raise CliError(
            f"{path} declares {len(declared)} entry points in `{ENTRY_POINT_GROUP}` "
            f"({', '.join(sorted(declared))}); a repository has one extension."
        )
    name = project.get("name")
    if not isinstance(name, str) or not name:
        raise CliError(f"{path} declares an extension but no [project] name, which names it.")
    [target] = declared.values()
    return ExtensionEntry(project=name, target=str(target))

"""Editing the ``[skills.sources]`` table of ``graftkit.toml`` in place.

Edits keep the file's comments and layout (tomlkit). The skills workflow validates an edit,
with everything it implies, and restores the file if anything fails.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import tomlkit
from cli_interview_kit import CliError
from tomlkit import TOMLDocument
from tomlkit.items import Table

from graftkit._core.identity import CONFIG_FILE


def edit_sources(root: Path, change: Callable[[Table], None]) -> None:
    """Apply a change to the ``[skills.sources]`` table of the root's config file."""
    path = root / CONFIG_FILE
    document = tomlkit.parse(path.read_text(encoding="utf-8"))
    change(child_table(child_table(document, "skills"), "sources", super_table=True))
    _ = path.write_text(tomlkit.dumps(document), encoding="utf-8")


def names(table: Table, key: str) -> list[str]:
    """Return a list of names from a table, empty if missing."""
    if key not in table:
        return []
    value = table[key]
    if not isinstance(value, list):
        raise CliError(f"`{key}` must be a list of names.")
    return [str(item) for item in value]


def set_names(table: Table, key: str, values: list[str]) -> None:
    """Set a list of names, or remove the key when the list is empty."""
    unique = list(dict.fromkeys(values))
    if unique:
        table[key] = unique
    elif key in table:
        del table[key]


def child_table(parent: TOMLDocument | Table, key: str, *, super_table: bool = False) -> Table:
    """Return a child table, created if missing."""
    if key not in parent:
        parent[key] = tomlkit.table(is_super_table=super_table)
    value = parent[key]
    if not isinstance(value, Table):
        raise CliError(f"`{key}` must be a table.")
    return value

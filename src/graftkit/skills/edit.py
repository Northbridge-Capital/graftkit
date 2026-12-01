"""Editing the ``[skills.sources]`` table of ``graftkit.toml`` in place.

Edits keep the file's comments and layout (tomlkit), and are validated before they are kept:
an edit that would leave an invalid configuration restores the file and fails.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import tomlkit
from cli_interview_kit import CliError
from tomlkit.items import Table

from graftkit.config import load_config
from graftkit.identity import CONFIG_FILE


def edit_sources(root: Path, change: Callable[[Table], None]) -> None:
    """Apply a change to ``[skills.sources]`` and keep it only if the file stays valid."""
    path = root / CONFIG_FILE
    original = path.read_text(encoding="utf-8")
    document = tomlkit.parse(original)
    skills = child_table(document, "skills")
    change(child_table(skills, "sources", super_table=True))
    _ = path.write_text(tomlkit.dumps(document), encoding="utf-8")
    try:
        _ = load_config(root)
    except CliError:
        _ = path.write_text(original, encoding="utf-8")
        raise


def names(table: Table, key: str) -> list[str]:
    """Return a list of names from a table, empty if missing."""
    if key not in table:
        return []
    return [str(item) for item in cast("list[Any]", table[key])]


def set_names(table: Table, key: str, values: list[str]) -> None:
    """Set a list of names, or remove the key when the list is empty."""
    unique = list(dict.fromkeys(values))
    if unique:
        table[key] = unique
    elif key in table:
        del table[key]


def child_table(parent: Any, key: str, *, super_table: bool = False) -> Table:
    """Return a child table, created if missing."""
    if key not in parent:
        parent[key] = tomlkit.table(is_super_table=super_table)
    return cast("Table", parent[key])

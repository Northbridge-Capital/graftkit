"""Reading TOML files, and editing them in place with their comments and layout kept."""

from __future__ import annotations

import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import tomlkit
from cli_interview_kit import CliError
from tomlkit import TOMLDocument
from tomlkit.items import Table


def read_toml(path: Path) -> dict[str, Any]:
    """Parse a TOML file, failing with its path and why it cannot be read."""
    try:
        return tomllib.loads(_text(path))
    except tomllib.TOMLDecodeError as error:
        raise CliError(_invalid(path, error)) from error


def edit_toml(path: Path, change: Callable[[TOMLDocument], None]) -> None:
    """Apply a change to a TOML file, missing meaning empty, and write it back unless it raises."""
    document = tomlkit.document() if not path.is_file() else _parse(path)
    change(document)
    path.parent.mkdir(parents=True, exist_ok=True)
    _ = path.write_text(tomlkit.dumps(document), encoding="utf-8")


def child_table(parent: TOMLDocument | Table, key: str, *, super_table: bool = False) -> Table:
    """Return a child table, created if missing."""
    if key not in parent:
        parent[key] = tomlkit.table(is_super_table=super_table)
    value = parent[key]
    if not isinstance(value, Table):
        raise CliError(f"`{key}` must be a table.")
    return value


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


def _parse(path: Path) -> TOMLDocument:
    """Parse a TOML file for editing, failing as ``read_toml`` does."""
    try:
        return tomlkit.parse(_text(path))
    except tomlkit.exceptions.ParseError as error:
        raise CliError(_invalid(path, error)) from error


def _text(path: Path) -> str:
    """Return a file's text, or fail with its path and why it cannot be read."""
    try:
        return path.read_text(encoding="utf-8")
    except OSError as error:
        raise CliError(f"Cannot read {path}: {error.strerror or error}.") from error


def _invalid(path: Path, error: Exception) -> str:
    """Return the one wording for a file that is not valid TOML."""
    return f"{path} is not valid TOML: {error}."

"""The settings workflow: show each setting and its layer; write or remove a value in one layer.

The user config is a TOML file of settings; a root keeps its own under ``[settings]``.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path

import tomlkit
from cli_interview_kit import CliError
from pydantic import Field, ValidationError
from tomlkit import TOMLDocument
from tomlkit.items import Table

from graftkit._core.errors import one_line
from graftkit._core.identity import CONFIG_FILE
from graftkit._core.models import FrozenModel
from graftkit._core.settings import Layer, Settings, load_settings, user_config_path
from graftkit._core.skills.edit import child_table


class SettingReport(FrozenModel):
    """One setting as ``config show`` reports it."""

    name: str = Field(description="The setting.")
    value: str | None = Field(description="Its value in force, None when unset.")
    layer: Layer = Field(description="The layer that value came from.")
    description: str = Field(description="What it means.")


class WriteReport(FrozenModel):
    """Where ``config`` wrote, and what a later layer still overrides."""

    path: Path = Field(description="The layer's file.")
    written: tuple[str, ...] = Field(description="The settings it changed; empty when none did.")
    overridden: dict[str, Layer] = Field(
        description="Written settings a later layer overrides, with that layer."
    )


def show(root: Path | None) -> tuple[SettingReport, ...]:
    """Return every setting, its value in force and the layer it came from."""
    layered = load_settings(layer_values(root, into_root=True) if root else None)
    return tuple(
        SettingReport(
            name=name,
            value=getattr(layered.settings, name),
            layer=layered.layers[name],
            description=field.description or "",
        )
        for name, field in Settings.model_fields.items()
    )


def layer_values(root: Path | None, *, into_root: bool) -> dict[str, str]:
    """Return the settings one layer holds: the root's ``[settings]``, or the user config."""
    path, table = _location(root, into_root=into_root)
    found = _table(_read(path), table) if path.is_file() else {}
    return {name: str(value) for name, value in found.items() if name in Settings.model_fields}


def write(root: Path | None, values: Mapping[str, str], *, into_root: bool) -> WriteReport:
    """Set the values that differ from one layer's, keeping the file's comments and layout."""
    try:
        _ = Settings.model_validate(values)
    except ValidationError as error:
        raise CliError(f"Invalid settings: {one_line(error)}.") from error
    before = layer_values(root, into_root=into_root)
    changed = {name: value for name, value in values.items() if value != before.get(name)}
    path, _ = _location(root, into_root=into_root)
    if not changed:
        return WriteReport(path=path, written=(), overridden={})

    def change(table: Table | TOMLDocument) -> None:
        """Set each changed value."""
        for name, value in changed.items():
            table[name] = value

    _ = _edit(root, change, into_root=into_root)
    target: Layer = "root" if into_root else "user"
    overridden = {
        setting.name: setting.layer
        for setting in show(root)
        if setting.name in changed and setting.layer != target
    }
    return WriteReport(path=path, written=tuple(changed), overridden=overridden)


def unset(root: Path | None, name: str, *, into_root: bool) -> Path | None:
    """Remove a setting from one layer; return the file, or None when it was not set there."""
    if name not in layer_values(root, into_root=into_root):
        return None

    def change(table: Table | TOMLDocument) -> None:
        """Remove the value."""
        del table[name]

    return _edit(root, change, into_root=into_root)


def _location(root: Path | None, *, into_root: bool) -> tuple[Path, str | None]:
    """Return a layer's file, and the table in it that holds the settings."""
    if not into_root:
        return user_config_path(), None
    if root is None:
        raise CliError(
            f"--root writes a root's [settings]; run it inside one, by its {CONFIG_FILE}."
        )
    return root / CONFIG_FILE, "settings"


def _edit(
    root: Path | None, change: Callable[[Table | TOMLDocument], None], *, into_root: bool
) -> Path:
    """Apply a change to a layer's settings table and write the file back."""
    path, table = _location(root, into_root=into_root)
    document = _read(path) if path.is_file() else tomlkit.document()
    change(child_table(document, table) if table else document)
    path.parent.mkdir(parents=True, exist_ok=True)
    _ = path.write_text(tomlkit.dumps(document), encoding="utf-8")
    return path


def _read(path: Path) -> TOMLDocument:
    """Parse a TOML file, failing with its path."""
    try:
        return tomlkit.parse(path.read_text(encoding="utf-8"))
    except (OSError, tomlkit.exceptions.ParseError) as error:
        raise CliError(f"Cannot read {path}: {error}.") from error


def _table(document: TOMLDocument, table: str | None) -> Mapping[str, object]:
    """Return the settings table of a document, empty when it has none."""
    if table is None:
        return document
    value = document.get(table, {})
    if not isinstance(value, Mapping):
        raise CliError(f"`{table}` must be a table.")
    return value

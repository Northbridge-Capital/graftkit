"""The settings workflow: show each setting and its layer; write or remove a value in one layer.

The user config is a TOML file of settings; a root keeps its own under ``[settings]``.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path

from cli_interview_kit import CliError
from pydantic import Field, ValidationError
from tomlkit import TOMLDocument
from tomlkit.items import Table

from graftkit._core.errors import one_line
from graftkit._core.models import FrozenModel
from graftkit._core.settings import (
    FileLayer,
    Layer,
    Settings,
    layer_file,
    layer_values,
    load_settings,
)
from graftkit._core.tomlfile import child_table, edit_toml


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
    layered = load_settings(root)
    return tuple(
        SettingReport(
            name=name,
            value=getattr(layered.settings, name),
            layer=layered.layers[name],
            description=field.description or "",
        )
        for name, field in Settings.model_fields.items()
    )


def current(root: Path | None, layer: FileLayer) -> dict[str, str]:
    """Return the known settings one file layer holds, as text."""
    found = layer_values(layer, root) if layer == "user" or root else {}
    return {name: str(value) for name, value in found.items() if name in Settings.model_fields}


def write(root: Path | None, values: Mapping[str, str], layer: FileLayer) -> WriteReport:
    """Set the values that differ from one layer's, keeping the file's comments and layout."""
    try:
        _ = Settings.model_validate(values)
    except ValidationError as error:
        raise CliError(f"Invalid settings: {one_line(error)}.") from error
    before = current(root, layer)
    changed = {name: value for name, value in values.items() if value != before.get(name)}
    path, _ = layer_file(layer, root)
    if not changed:
        return WriteReport(path=path, written=(), overridden={})

    def change(table: Table | TOMLDocument) -> None:
        """Set each changed value."""
        for name, value in changed.items():
            table[name] = value

    _ = _edit(root, change, layer)
    overridden = {
        setting.name: setting.layer
        for setting in show(root)
        if setting.name in changed and setting.layer != layer
    }
    return WriteReport(path=path, written=tuple(changed), overridden=overridden)


def unset(root: Path | None, name: str, layer: FileLayer) -> Path | None:
    """Remove a setting from one layer; return the file, or None when it was not set there."""
    if name not in current(root, layer):
        return None

    def change(table: Table | TOMLDocument) -> None:
        """Remove the value."""
        del table[name]

    return _edit(root, change, layer)


def _edit(
    root: Path | None, change: Callable[[Table | TOMLDocument], None], layer: FileLayer
) -> Path:
    """Apply a change to a layer's settings table and write the file back."""
    path, table = layer_file(layer, root)
    edit_toml(path, lambda document: change(child_table(document, table) if table else document))
    return path

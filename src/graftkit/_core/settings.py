"""Settings: the values that tie the CLI to an organisation, in one place.

Layers, each overriding the one before: the default, the user config, the root's ``[settings]``,
the environment.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Literal

from cli_interview_kit import CliError
from pydantic import Field, ValidationError

from graftkit._core.identity import CLI_NAME, CONFIG_FILE, env_var, user_folder
from graftkit._core.models import FrozenModel
from graftkit._core.patterns import EMAIL, ORGANISATION, REPOSITORY
from graftkit._core.tomlfile import read_toml

# The user settings file; the variable keeps its released name, ``GRAFTKIT_CONFIG``.
SETTINGS_ENV = env_var("CONFIG")

Layer = Literal["default", "user", "root", "environment"]
"""Where a setting's value comes from, each layer overriding the one before."""

FileLayer = Literal["user", "root"]
"""A layer kept in a file, which ``config`` writes."""


class Settings(FrozenModel):
    """Every setting, as ``graftkit.toml``'s ``[settings]`` and the user config spell them."""

    content_repository: str | None = Field(
        default=None,
        pattern=REPOSITORY,
        description="The content repository (shared skills, bundles, allow-list), ``owner/name``.",
    )
    organisation: str | None = Field(
        default=None,
        pattern=ORGANISATION,
        description="The GitHub organisation the ``org`` commands work across.",
    )
    git_name: str | None = Field(
        default=None,
        min_length=1,
        description="The git author name ``org clone`` sets on each clone; default git's own.",
    )
    git_email: str | None = Field(
        default=None,
        pattern=EMAIL,
        description="The git author email ``org clone`` sets on each clone; default git's own.",
    )

    def require(self, name: str) -> str:
        """Return a setting, or fail with how to set it."""
        value: object = getattr(self, name)
        if not isinstance(value, str):
            root, user, environment = (
                layer_location(layer, name) for layer in ("root", "user", "environment")
            )
            raise CliError(
                f"The setting `{name}` is not set. Add it under {root}, or to {user}, or set "
                f"{environment}; `{CLI_NAME} config` asks for every setting."
            )
        return value


def user_settings_path() -> Path:
    """Return where the user's settings file is read from."""
    if explicit := os.environ.get(SETTINGS_ENV):
        return Path(explicit)
    return user_folder("config") / "config.toml"


def layer_location(layer: Layer, name: str) -> str:
    """Return where a layer sets a setting, as every message names it."""
    match layer:
        case "default":
            return "the default"
        case "user":
            return str(user_settings_path())
        case "root":
            return f"[settings] in {CONFIG_FILE}"
        case "environment":
            return env_var(name)


def layer_file(layer: FileLayer, root: Path | None) -> tuple[Path, str | None]:
    """Return a layer's file and the table in it that holds the settings, None for the top."""
    if layer == "user":
        return user_settings_path(), None
    if root is None:
        raise CliError(f"Only a root has [settings]; run this inside one, by its {CONFIG_FILE}.")
    return root / CONFIG_FILE, "settings"


def layer_values(layer: Layer, root: Path | None) -> dict[str, object]:
    """Return what one layer sets, as written; empty for a missing file or outside a root."""
    if layer == "default":
        return {}
    if layer == "environment":
        return {
            name: value
            for name in Settings.model_fields
            if (value := os.environ.get(env_var(name)))
        }
    if layer == "root" and root is None:
        return {}
    path, table = layer_file(layer, root)
    if not path.is_file():
        return {}
    document = read_toml(path)
    values = document.get(table, {}) if table else document
    if not isinstance(values, Mapping):
        raise CliError(f"`{table}` in {path} must be a table.")
    return dict(values)


class Layered(FrozenModel):
    """The settings in force, and the layer each value came from."""

    settings: Settings = Field(description="Every layer merged.")
    layers: dict[str, Layer] = Field(description="Each setting's layer, by name.")


def load_settings(root: Path | None = None) -> Layered:
    """Merge every layer into the settings in force, recording where each value came from."""
    merged: dict[str, object] = {}
    layers: dict[str, Layer] = dict.fromkeys(Settings.model_fields, "default")
    order: tuple[Layer, ...] = ("user", "root", "environment")
    for layer in order:
        values = layer_values(layer, root)
        try:
            _ = Settings.model_validate(values)
        except ValidationError as error:
            raise CliError(_invalid(layer, error)) from error
        merged.update(values)
        layers.update(dict.fromkeys(values, layer))
    return Layered(settings=Settings.model_validate(merged), layers=layers)


def _invalid(layer: Layer, error: ValidationError) -> str:
    """Return why a layer's settings are refused: each value, where it is set, and what is wrong."""
    issues: list[str] = []
    for issue in error.errors():
        name = ".".join(str(part) for part in issue["loc"])
        issues.append(
            f"{name} = `{issue['input']}` in {layer_location(layer, name)}: {issue['msg']}"
        )
    return f"Invalid setting: {'; '.join(issues)}."

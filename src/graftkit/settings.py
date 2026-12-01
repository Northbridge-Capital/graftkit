"""Settings: the values that tie the CLI to an organisation, in one place.

The core holds no organisation's repositories. Each setting is read from these layers, each
overriding the one before:

1. the built-in default (none, for every setting so far);
2. the user's config file: ``$GRAFTKIT_CONFIG``, else ``$XDG_CONFIG_HOME/graftkit/
   config.toml``, else ``~/.config/graftkit/config.toml``;
3. the ``[settings]`` table of the root's ``graftkit.toml`` (committed, so CI and every
   teammate get it);
4. ``GRAFTKIT_<SETTING>`` environment variables, e.g. ``GRAFTKIT_CONTENT_REPOSITORY``.

A command that needs a setting nobody gave fails with how to set it.
"""

from __future__ import annotations

import os
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from cli_interview_kit import CliError
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from graftkit.errors import one_line
from graftkit.identity import CONFIG_FILE, env_var, user_folder
from graftkit.patterns import REPOSITORY

CONFIG_ENV = env_var("CONFIG")


class Settings(BaseModel):
    """Every setting, as ``graftkit.toml``'s ``[settings]`` and the user config spell them."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    content_repository: str | None = Field(
        default=None,
        pattern=REPOSITORY,
        description="The content repository (shared skills, bundles, allow-list), ``owner/name``.",
    )

    def require(self, name: str) -> str:
        """Return a setting, or fail with how to set it."""
        value: object = getattr(self, name)
        if not isinstance(value, str):
            raise CliError(
                f'The setting `{name}` is not set. Add `{name} = "owner/name"` under '
                f"[settings] in {CONFIG_FILE}, or to {user_config_path()}, or set "
                f"{env_var(name)}."
            )
        return value


def user_config_path() -> Path:
    """Return where the user's config file is read from."""
    if explicit := os.environ.get(CONFIG_ENV):
        return Path(explicit)
    return user_folder("config") / "config.toml"


def load_settings(root_settings: Mapping[str, Any] | None = None) -> Settings:
    """Merge every layer into the settings in force."""
    merged: dict[str, Any] = {}
    for where, layer in (
        (str(user_config_path()), _user_config()),
        (f"[settings] in {CONFIG_FILE}", dict(root_settings or {})),
        ("the environment", _environment()),
    ):
        try:
            _ = Settings.model_validate(layer)
        except ValidationError as error:
            raise CliError(f"Invalid settings in {where}: {one_line(error)}.") from error
        merged.update(layer)
    return Settings.model_validate(merged)


def _user_config() -> dict[str, Any]:
    """Read the user's config file; missing means empty."""
    path = user_config_path()
    if not path.is_file():
        return {}
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise CliError(f"Cannot read {path}: {error}.") from error


def _environment() -> dict[str, Any]:
    """Read ``GRAFTKIT_<SETTING>`` variables for every known setting."""
    return {
        name: value for name in Settings.model_fields if (value := os.environ.get(env_var(name)))
    }

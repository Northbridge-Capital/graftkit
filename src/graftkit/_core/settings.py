"""Settings: the values that tie the CLI to an organisation, in one place.

Layers, each overriding the one before: the user config, the root's ``[settings]``, the environment.
"""

from __future__ import annotations

import os
import tomllib
from collections.abc import Mapping
from pathlib import Path

from cli_interview_kit import CliError
from pydantic import Field, ValidationError

from graftkit._core.errors import one_line
from graftkit._core.identity import CONFIG_FILE, env_var, user_folder
from graftkit._core.models import FrozenModel
from graftkit._core.patterns import EMAIL, ORGANISATION, REPOSITORY

CONFIG_ENV = env_var("CONFIG")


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
            raise CliError(
                f"The setting `{name}` is not set. Add it under [settings] in {CONFIG_FILE}, "
                f"or to {user_config_path()}, or set {env_var(name)}."
            )
        return value


def user_config_path() -> Path:
    """Return where the user's config file is read from."""
    if explicit := os.environ.get(CONFIG_ENV):
        return Path(explicit)
    return user_folder("config") / "config.toml"


def load_settings(root_settings: Mapping[str, object] | None = None) -> Settings:
    """Merge every layer into the settings in force."""
    merged: dict[str, object] = {}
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


def _user_config() -> dict[str, object]:
    """Read the user's config file; missing means empty."""
    path = user_config_path()
    if not path.is_file():
        return {}
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise CliError(f"Cannot read {path}: {error}.") from error


def _environment() -> dict[str, object]:
    """Read ``GRAFTKIT_<SETTING>`` variables for every known setting."""
    return {
        name: value for name in Settings.model_fields if (value := os.environ.get(env_var(name)))
    }

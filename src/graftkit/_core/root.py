"""Finding the repository root a command runs in, and what commands learn about it."""

from __future__ import annotations

import os
from functools import cached_property
from pathlib import Path

from cli_interview_kit import CliError
from pydantic import Field

from graftkit._core.config import Config, load_config
from graftkit._core.identity import CONFIG_FILE, env_var
from graftkit._core.models import FrozenModel
from graftkit._core.project import PROJECT_FILE, ExtensionEntry, declared_extension
from graftkit._core.settings import Settings, load_settings

ROOT_ENV = env_var("ROOT")
"""Names the root explicitly, instead of searching upwards from the working directory."""


class Repo(FrozenModel):
    """The repository root a command runs in, as the core hands it to every command.

    Attributes
    ----------
    settings
        The settings in force, every layer merged; read on first use.

    Methods
    -------
    load
        Read and validate the root at a path.
    """

    root: Path = Field(description="The absolute path of the folder holding ``graftkit.toml``.")
    config: Config = Field(description="The root's validated ``graftkit.toml``.")
    extension: ExtensionEntry | None = Field(
        default=None,
        description="The extension the root's ``pyproject.toml`` declares, if it declares one.",
    )

    # Read on first use, so an invalid setting fails only the commands that need settings.
    @cached_property
    def settings(self) -> Settings:
        """The settings in force, every layer merged."""
        return load_settings(self.root).settings

    @classmethod
    def load(cls, root: Path) -> Repo:
        """Return the repository at a root, with its configuration validated.

        Parameters
        ----------
        root
            A folder holding ``graftkit.toml``.

        Returns
        -------
        The repository.

        Raises
        ------
        CliError
            If ``graftkit.toml`` or the extension's declaration is invalid, or the root both
            declares an extension and pins a core.
        """
        root = root.resolve()
        config = load_config(root)
        extension = declared_extension(root)
        if extension is not None and config.cli.core is not None:
            raise CliError(
                f"{root / CONFIG_FILE} pins core {config.cli.core}, but {PROJECT_FILE} declares an "
                "extension, whose core is its own graftkit dependency; remove [cli] core."
            )
        return cls(root=root, config=config, extension=extension)


def find_root(start: Path) -> Path | None:
    """Return the nearest folder at or above ``start`` that holds ``graftkit.toml``."""
    start = start.resolve()
    for folder in (start, *start.parents):
        if (folder / CONFIG_FILE).is_file():
            return folder
    return None


def locate(cwd: Path, explicit: Path | None = None) -> Path | None:
    """Return the root to use: explicit, then ``GRAFTKIT_ROOT``, then the nearest one."""
    named = explicit if explicit is not None else os.environ.get(ROOT_ENV)
    if named:
        root = Path(named).resolve()
        if not (root / CONFIG_FILE).is_file():
            raise CliError(f"{root} has no {CONFIG_FILE}.")
        return root
    return find_root(cwd)

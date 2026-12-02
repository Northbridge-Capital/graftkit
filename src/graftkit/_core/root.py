"""Finding the repository root a command runs in, and what commands learn about it."""

from __future__ import annotations

import os
from pathlib import Path

from cli_interview_kit import CliError
from pydantic import Field

from graftkit._core.config import Config, load_config
from graftkit._core.identity import CONFIG_FILE, env_var
from graftkit._core.models import FrozenModel
from graftkit._core.settings import Settings, load_settings

ROOT_ENV = env_var("ROOT")
"""Names the root explicitly, instead of searching upwards from the working directory."""


class Repo(FrozenModel):
    """The repository root a command runs in, as the core hands it to every command.

    Methods
    -------
    load
        Read and validate the root at a path.
    """

    root: Path = Field(description="The absolute path of the folder holding ``graftkit.toml``.")
    config: Config = Field(description="The root's validated ``graftkit.toml``.")
    settings: Settings = Field(description="The settings in force, every layer merged.")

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
        """
        root = root.resolve()
        config = load_config(root)
        settings = load_settings(config.settings.model_dump(exclude_unset=True)).settings
        return cls(root=root, config=config, settings=settings)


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

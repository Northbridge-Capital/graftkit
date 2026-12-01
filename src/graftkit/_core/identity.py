"""The tool's name, and everything derived from it: files, environment variables, folders."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

CLI_NAME = "graftkit"
"""The command, and the stem of every file, variable and folder the tool uses."""

CONFIG_FILE = f"{CLI_NAME}.toml"
"""The file whose presence marks a repository root."""

LOCK_FILE = f"{CLI_NAME}.lock"
"""What the skills commands installed, next to the config file."""

ENV_PREFIX = f"{CLI_NAME.upper()}_"


def env_var(name: str) -> str:
    """Return the environment variable for a name, e.g. ``ROOT`` -> ``GRAFTKIT_ROOT``."""
    return f"{ENV_PREFIX}{name.upper()}"


def user_folder(kind: Literal["config", "cache"]) -> Path:
    """Return the tool's per-user folder, following the XDG base directory convention."""
    variable, default = {
        "config": ("XDG_CONFIG_HOME", ".config"),
        "cache": ("XDG_CACHE_HOME", ".cache"),
    }[kind]
    return Path(os.environ.get(variable) or Path.home() / default) / CLI_NAME

"""The public package: its version."""

from __future__ import annotations

from importlib.metadata import version

import graftkit
from graftkit.testing import run


def test_version_is_the_installed_distribution_version() -> None:
    assert graftkit.__version__ == version("graftkit")


def test_version_flag() -> None:
    assert run(None, "--version").out.strip() == f"graftkit {graftkit.__version__}"

"""The public package: its version and the names it re-exports."""

from __future__ import annotations

from importlib.metadata import version

import graftkit
from graftkit.testing import run


def test_version_is_the_installed_distribution_version() -> None:
    assert graftkit.__version__ == version("graftkit")


def test_version_flag() -> None:
    assert run(None, "--version").out.strip() == f"graftkit {graftkit.__version__}"


def test_an_extension_needs_only_graftkit_for_the_kit_names_it_uses() -> None:
    import cli_interview_kit

    names = ("App", "ChoiceSource", "CustomKind", "Interaction", "Validator")
    helpers = ("byte_size", "parse_kv", "whole_number")
    for name in (*names, *helpers):
        assert getattr(graftkit, name) is getattr(cli_interview_kit, name)
        assert name in graftkit.__all__

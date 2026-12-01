"""Editing ``graftkit.toml`` in place."""

from __future__ import annotations

import pytest
import tomlkit
from cli_interview_kit import CliError

from graftkit._core.skills.edit import child_table, names, set_names


def test_child_tables_are_created_and_kept() -> None:
    document = tomlkit.parse('[skills]\nharnesses = ["codex"]  # mine\n')
    sources = child_table(child_table(document, "skills"), "sources", super_table=True)
    set_names(child_table(sources, "shared"), "bundles", ["common", "common", "python"])
    text = tomlkit.dumps(document)
    assert "# mine" in text
    assert names(child_table(child_table(document, "skills"), "sources")["shared"], "bundles") == [
        "common",
        "python",
    ]


def test_a_malformed_file_fails_with_the_key() -> None:
    document = tomlkit.parse('skills = "not a table"\n[cli]\nbundles = "not a list"\n')
    with pytest.raises(CliError, match="`skills` must be a table"):
        _ = child_table(document, "skills")
    with pytest.raises(CliError, match="`bundles` must be a list of names"):
        _ = names(child_table(document, "cli"), "bundles")

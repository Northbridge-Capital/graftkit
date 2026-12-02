"""Reading TOML files, and editing them in place."""

from __future__ import annotations

from pathlib import Path

import pytest
import tomlkit
from cli_interview_kit import CliError

from graftkit._core.tomlfile import child_table, edit_toml, names, read_toml, set_names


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


def test_read_toml_names_the_file_and_why(tmp_path: Path) -> None:
    path = tmp_path / "x.toml"
    with pytest.raises(CliError, match=r"Cannot read .*x\.toml"):
        _ = read_toml(path)
    _ = path.write_text("[broken\n")
    with pytest.raises(CliError, match=r"x\.toml is not valid TOML"):
        _ = read_toml(path)
    _ = path.write_text('a = "b"\n')
    assert read_toml(path) == {"a": "b"}


def test_edit_toml_keeps_comments_creates_a_missing_file_and_writes_nothing_on_failure(
    tmp_path: Path,
) -> None:
    path = tmp_path / "new" / "x.toml"

    def add(document: tomlkit.TOMLDocument) -> None:
        document["a"] = 1

    edit_toml(path, add)
    assert read_toml(path) == {"a": 1}
    _ = path.write_text("a = 1  # mine\n")

    def refuse(document: tomlkit.TOMLDocument) -> None:
        document["a"] = 2
        raise CliError("no")

    with pytest.raises(CliError):
        edit_toml(path, refuse)
    assert path.read_text() == "a = 1  # mine\n"
    _ = path.write_text("[broken\n")
    with pytest.raises(CliError, match="is not valid TOML"):
        edit_toml(path, lambda document: None)

"""Reading the extension a root's ``pyproject.toml`` declares."""

from __future__ import annotations

from pathlib import Path

import pytest
from cli_interview_kit import CliError

from graftkit._core.project import ExtensionEntry, declared_extension

GROUP = '[project.entry-points."graftkit.extensions"]'


def _root(tmp_path: Path, pyproject: str | None) -> Path:
    if pyproject is not None:
        _ = (tmp_path / "pyproject.toml").write_text(pyproject, encoding="utf-8")
    return tmp_path


def test_the_declared_entry_point_is_the_extension_whatever_its_key(tmp_path: Path) -> None:
    root = _root(tmp_path, f'[project]\nname = "billing"\n\n{GROUP}\nanything = "pkg.cli:EXT"\n')
    assert declared_extension(root) == ExtensionEntry(project="billing", target="pkg.cli:EXT")


@pytest.mark.parametrize(
    "pyproject",
    [
        None,
        "[tool.other]\nx = 1\n",
        '[project]\nname = "billing"\n',
        '[project]\nname = "billing"\n\n[project.entry-points."other.group"]\nx = "a:B"\n',
    ],
)
def test_no_declaration_is_no_extension(tmp_path: Path, pyproject: str | None) -> None:
    assert declared_extension(_root(tmp_path, pyproject)) is None


@pytest.mark.parametrize(
    ("pyproject", "message"),
    [
        (f'[project]\nname = "billing"\n\n{GROUP}\na = "x:A"\nb = "x:B"\n', "has one extension"),
        (f'[project]\nversion = "1.0"\n\n{GROUP}\na = "x:A"\n', "no \\[project\\] name"),
    ],
)
def test_an_unusable_declaration_says_why(tmp_path: Path, pyproject: str, message: str) -> None:
    with pytest.raises(CliError, match=message):
        _ = declared_extension(_root(tmp_path, pyproject))

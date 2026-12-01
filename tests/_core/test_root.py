"""Finding and loading the root."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from cli_interview_kit import CliError

from graftkit import __version__
from graftkit._core.root import ROOT_ENV, Repo, find_root, locate

from builders import CORE


def test_finds_nearest_root_from_a_subfolder(graftkit_root: Callable[[str], Path]) -> None:
    root = graftkit_root(CORE)
    deep = root / "a" / "b"
    deep.mkdir(parents=True)
    assert find_root(deep) == root.resolve()


def test_no_root(tmp_path: Path) -> None:
    assert find_root(tmp_path) is None
    assert locate(tmp_path) is None


def test_explicit_root_wins_over_environment(
    graftkit_root: Callable[[str], Path], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    explicit, from_env = graftkit_root(CORE), graftkit_root(CORE)
    monkeypatch.setenv(ROOT_ENV, str(from_env))
    assert locate(tmp_path, explicit) == explicit.resolve()
    assert locate(tmp_path) == from_env.resolve()


def test_named_root_without_config(tmp_path: Path) -> None:
    with pytest.raises(CliError, match=r"has no graftkit\.toml"):
        _ = locate(tmp_path, tmp_path)


def test_repo_load(graftkit_root: Callable[[str], Path]) -> None:
    root = graftkit_root(CORE)
    repo = Repo.load(root)
    assert repo.root == root.resolve()
    assert repo.config.cli.core == __version__

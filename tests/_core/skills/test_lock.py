"""Reading ``graftkit.lock``."""

from __future__ import annotations

from pathlib import Path

import pytest
from cli_interview_kit import CliError

from graftkit._core.skills.lock import load_lock


def test_invalid_lock(tmp_path: Path) -> None:
    _ = (tmp_path / "graftkit.lock").write_text("{}")
    with pytest.raises(CliError, match="restore it from git"):
        _ = load_lock(tmp_path)


def test_future_lock_format(tmp_path: Path) -> None:
    _ = (tmp_path / "graftkit.lock").write_text('{"lock_version": 2, "inputs": "x", "sources": {}}')
    with pytest.raises(CliError, match="has format 2"):
        _ = load_lock(tmp_path)

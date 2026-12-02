"""Running git and gh: output, and failures that name the command."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from cli_interview_kit import CliError

from graftkit._core.process import run_program


def test_git_or_gh_that_cannot_start(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda n: "/no/such/binary")
    with pytest.raises(CliError, match="`git status` did not run"):
        _ = run_program("git", "status")


def test_a_missing_program_says_how_to_install_it(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda n: None)
    with pytest.raises(CliError, match=r"`gh` is not on the PATH\. Install the GitHub CLI"):
        _ = run_program("gh", "repo", "clone")


def test_a_failure_carries_the_program_s_message(tmp_path: Path) -> None:
    with pytest.raises(CliError, match="`git status` failed: fatal: not a git repository"):
        _ = run_program("git", "status", cwd=tmp_path)

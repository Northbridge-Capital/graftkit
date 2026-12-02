"""Running git, gh and uv: output, and failures that name the command and say how to fix it."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from cli_interview_kit import CliError

from graftkit._core.process import ProgramUnavailable, run_program


def test_returns_what_the_program_printed() -> None:
    assert run_program("git", "--version").startswith(b"git version")


def test_a_program_that_cannot_start(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda n: "/no/such/binary")
    with pytest.raises(ProgramUnavailable, match="`git status` did not run"):
        _ = run_program("git", "status", "--porcelain")


@pytest.mark.parametrize(
    ("program", "hint"),
    [("gh", "Install the GitHub CLI"), ("git", "Install git."), ("uv", "Install uv from")],
)
def test_a_missing_program_says_how_to_install_it(
    monkeypatch: pytest.MonkeyPatch, program: str, hint: str
) -> None:
    monkeypatch.setattr(shutil, "which", lambda n: None)
    with pytest.raises(ProgramUnavailable, match=rf"`{program}` is not on the PATH\. {hint}"):
        _ = run_program(program, "x")


def test_a_failure_carries_the_program_s_message(tmp_path: Path) -> None:
    with pytest.raises(CliError, match="`git status` failed: fatal: not a git repository"):
        _ = run_program("git", "status", cwd=tmp_path)


@pytest.mark.parametrize(
    ("status", "hint"),
    [("401", "is `gh` logged in"), ("403", "rate limited"), ("404", "does it exist")],
)
def test_a_github_status_gets_a_hint(
    monkeypatch: pytest.MonkeyPatch, status: str, hint: str
) -> None:
    def refuse(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(command, 1, b"", f"gh: no (HTTP {status})".encode())

    monkeypatch.setattr(shutil, "which", lambda n: "/usr/bin/gh")
    monkeypatch.setattr(subprocess, "run", refuse)
    with pytest.raises(CliError, match=rf"`gh api repos/o/r` failed: .*\({hint}"):
        _ = run_program("gh", "api", "repos/o/r")

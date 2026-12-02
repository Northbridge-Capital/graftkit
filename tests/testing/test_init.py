"""The public test helpers."""

from __future__ import annotations

from pathlib import Path

import pytest
from cli_interview_kit import CliError

from graftkit.testing import FakeGit, FakeGitHub


def test_the_fake_github_reports_an_unknown_commit_as_gh_does() -> None:
    with pytest.raises(CliError, match="HTTP 404"):
        _ = FakeGitHub().files("o/r", "0" * 40, ("",))


def test_the_fake_git_fails_as_git_and_gh_do(tmp_path: Path) -> None:
    fake = FakeGit()
    fake.clone("acme/tools", tmp_path / "tools", {})
    with pytest.raises(CliError, match="already exists"):
        fake.clone("acme/tools", tmp_path / "tools", {})
    with pytest.raises(CliError, match="not a git repository"):
        _ = fake.branch(tmp_path / "elsewhere")


def test_the_fake_git_needs_a_folder_to_apply_a_proposed_change() -> None:
    with pytest.raises(AssertionError, match=r"FakeGit\.content"):
        _ = FakeGit().propose("acme/tools", "b", "t", "body", lambda clone: None)

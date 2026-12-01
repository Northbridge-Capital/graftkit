"""The public test helpers."""

from __future__ import annotations

import pytest
from cli_interview_kit import CliError

from graftkit.testing import FakeGitHub


def test_the_fake_github_reports_an_unknown_commit_as_gh_does() -> None:
    with pytest.raises(CliError, match="HTTP 404"):
        _ = FakeGitHub().files("o/r", "0" * 40, ("",))

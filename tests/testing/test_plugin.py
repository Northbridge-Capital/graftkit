"""The pytest plugin's fixtures."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from graftkit.testing import Result

from builders import CORE


def test_plugin_fixtures(
    graftkit_root: Callable[[str], Path],
    graftkit_run: Callable[..., Result],
    fake_github: object,
) -> None:
    from graftkit.testing import FakeGitHub

    assert isinstance(fake_github, FakeGitHub)
    result = graftkit_run(graftkit_root(CORE), "describe", github=fake_github)
    assert result.code == 0
    assert "graftkit doctor" in result.out
    usage = graftkit_run(None, "no-such-command")
    assert usage.code == 2

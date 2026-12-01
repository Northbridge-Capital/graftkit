"""The pytest plugin of ``graftkit.testing``, registered as the ``graftkit`` plugin."""

from __future__ import annotations

import itertools
from collections.abc import Callable
from pathlib import Path

import pytest

from graftkit.testing import FakeGitHub, Result, isolate, make_root, run


@pytest.fixture
def graftkit_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[[str], Path]:
    """Return a factory of temporary roots, with the developer's environment kept out."""
    isolate(monkeypatch, tmp_path)
    numbers = itertools.count()

    def factory(config: str) -> Path:
        return make_root(tmp_path / f"root{next(numbers)}", config)

    return factory


@pytest.fixture
def graftkit_run() -> Callable[..., Result]:
    """Return ``run``: run the CLI in a root and capture its output."""
    return run


@pytest.fixture
def fake_github() -> FakeGitHub:
    """Return an in-memory GitHub; pass it as ``graftkit_run(..., github=fake_github)``."""
    return FakeGitHub()

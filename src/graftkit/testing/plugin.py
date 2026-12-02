"""The pytest plugin of ``graftkit.testing``, registered as the ``graftkit`` plugin."""

from __future__ import annotations

import itertools
from collections.abc import Callable
from pathlib import Path

import pytest

from graftkit.testing import FakeGit, FakeGitHub, Result, isolate, make_root, run


@pytest.fixture
def graftkit_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[[str], Path]:
    """Return a factory of temporary roots, with the developer's environment kept out.

    Parameters
    ----------
    tmp_path
        pytest's temporary folder for the test; the roots go in it.
    monkeypatch
        pytest's monkeypatch, which keeps the developer's environment out.

    Returns
    -------
    A function taking a ``graftkit.toml`` text and returning a new root holding it.
    """
    isolate(monkeypatch, tmp_path)
    numbers = itertools.count()

    def factory(config: str) -> Path:
        """Create a root holding this ``graftkit.toml``."""
        return make_root(tmp_path / f"root{next(numbers)}", config)

    return factory


@pytest.fixture
def graftkit_run() -> Callable[..., Result]:
    """Return ``run``: run the CLI in a root and capture its output.

    Returns
    -------
    ``graftkit.testing.run``.
    """
    return run


@pytest.fixture
def fake_github() -> FakeGitHub:
    """Return an in-memory GitHub; pass it as ``graftkit_run(..., github=fake_github)``.

    Returns
    -------
    A new, empty ``FakeGitHub``.
    """
    return FakeGitHub()


@pytest.fixture
def fake_git() -> FakeGit:
    """Return an in-memory git; pass it as ``graftkit_run(..., git=fake_git)``.

    Returns
    -------
    A new ``FakeGit``, with no clones and ``WRITE`` access.
    """
    return FakeGit()

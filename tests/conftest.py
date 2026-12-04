"""Shared fixtures: temporary roots and importable fake extensions."""

from __future__ import annotations

import itertools
import sys
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from graftkit._core import context
from graftkit._core.project import ENTRY_POINT_GROUP

from builders import CONTENT_REPOSITORY, GIT_IDENTITY, OfflineFetcher, OfflineGit

pytest_plugins = ["graftkit.testing.plugin"]

_COUNTER = itertools.count()

EXTENSION_SOURCE = """
from cli_interview_kit import Command, Interview, Question
from graftkit import Extension


def commands(repo):
    def hello(invocation):
        invocation.console.print(f"hello {invocation.answers['name']} from {repo.root.name}")

    return (
        Command(
            name="hello",
            help="Say hello.",
            interview=Interview(
                questions=(
                    Question(
                        key="name",
                        section="greeting",
                        kind="text",
                        prompt="Name",
                        help="Who to greet.",
                        default="world",
                    ),
                )
            ),
            run=hello,
        ),
        Command(name="group", help="A group.", subcommands=(
            Command(name="leaf", help="A leaf.", run=lambda invocation: None),
        )),
    )


EXTENSION = Extension(commands=commands)
NOT_AN_EXTENSION = 42
CLASHING = Extension(
    commands=lambda repo: (Command(name="doctor", help="Mine.", run=lambda invocation: None),),
)
"""


# Requesting graftkit_root runs its isolation first, so these settings are not wiped by it.
@pytest.fixture(autouse=True)
def _clean_env(graftkit_root: object, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the developer's own environment and config out; use neutral test settings."""
    # The launcher honours uv's own variable for where a root's environment lives.
    monkeypatch.delenv("UV_PROJECT_ENVIRONMENT", raising=False)
    monkeypatch.setenv("GRAFTKIT_CONTENT_REPOSITORY", CONTENT_REPOSITORY)
    # A test that passes no ``github=`` or ``git=`` fails instead of reaching the real ones.
    monkeypatch.setattr(context, "GitHubCLI", OfflineFetcher)
    monkeypatch.setattr(context, "GitCLI", OfflineGit)
    for name, value in GIT_IDENTITY.items():
        monkeypatch.setenv(name, value)


@pytest.fixture
def extension_module(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """Return the name of an importable module defining fake extensions."""
    name = f"fake_extension_{next(_COUNTER)}"
    folder = tmp_path / "site"
    folder.mkdir(exist_ok=True)
    _ = (folder / f"{name}.py").write_text(EXTENSION_SOURCE, encoding="utf-8")
    monkeypatch.syspath_prepend(str(folder))
    yield name
    _ = sys.modules.pop(name, None)


@pytest.fixture
def extension_root(
    graftkit_root: Callable[[str], Path], extension_module: str
) -> Callable[[str], Path]:
    """Return a factory of roots whose project ``acme`` declares a fake extension by target."""

    def make(target: str = "EXTENSION") -> Path:
        root = graftkit_root("")
        reference = target if ":" in target else f"{extension_module}:{target}"
        _ = (root / "pyproject.toml").write_text(
            f'[project]\nname = "acme"\n\n[project.entry-points."{ENTRY_POINT_GROUP}"]\n'
            f'acme = "{reference}"\n',
            encoding="utf-8",
        )
        return root

    return make

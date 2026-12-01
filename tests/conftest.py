"""Shared fixtures: temporary roots and importable fake extensions."""

from __future__ import annotations

import itertools
import sys
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from graftkit import testing
from graftkit.extension import ENTRY_POINT_GROUP
from graftkit.testing import isolate

pytest_plugins = ["graftkit.testing.plugin"]

_COUNTER = itertools.count()

EXTENSION_SOURCE = """
from cli_interview_kit import Command, Interview, Question
from graftkit import Extension


def _hello(invocation):
    invocation.console.print(f"hello {invocation.answers['name']} from {ROOT}")


def commands(repo):
    global ROOT
    ROOT = repo.root.name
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
            run=_hello,
        ),
        Command(name="group", help="A group.", subcommands=(
            Command(name="leaf", help="A leaf.", run=lambda invocation: None),
        )),
    )


EXTENSION = Extension(name="fake", commands=commands)
WRONG_NAME = Extension(name="other", commands=commands)
NOT_AN_EXTENSION = 42
CLASHING = Extension(
    name="clashing",
    commands=lambda repo: (Command(name="doctor", help="Mine.", run=lambda invocation: None),),
)
"""


CONTENT_REPOSITORY = "example/agent-skills"


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Keep the developer's own environment and config out; use neutral test settings."""
    isolate(monkeypatch, tmp_path)
    # The launcher honours uv's own variable for where a root's environment lives.
    monkeypatch.delenv("UV_PROJECT_ENVIRONMENT", raising=False)
    monkeypatch.setenv("GRAFTKIT_CONTENT_REPOSITORY", CONTENT_REPOSITORY)


@pytest.fixture
def make_root(tmp_path: Path) -> Callable[[str], Path]:
    """Return a factory of roots holding the given graftkit.toml content."""

    def make(content: str) -> Path:
        return testing.make_root(tmp_path / f"repo{next(_COUNTER)}", content)

    return make


@pytest.fixture
def extension_module(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """Return the name of an importable module defining fake extensions."""
    name = f"fake_extension_{next(_COUNTER)}"
    folder = tmp_path / "site"
    folder.mkdir(exist_ok=True)
    _ = (folder / f"{name}.py").write_text(EXTENSION_SOURCE, encoding="utf-8")
    monkeypatch.syspath_prepend(str(folder))
    # A real installed distribution, so discovery runs through importlib.metadata unpatched.
    dist_info = folder / f"{name}-1.0.dist-info"
    dist_info.mkdir()
    _ = (dist_info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {name}\nVersion: 1.0\n")
    points = {
        "fake": "EXTENSION",
        "clashing": "CLASHING",
        "not-an-extension": "NOT_AN_EXTENSION",
        "wrong-name": "WRONG_NAME",
        "missing": "NO_SUCH_ATTRIBUTE",
    }
    lines = [f"{point} = {name}:{attribute}" for point, attribute in points.items()]
    lines.append("broken = nb_no_such_module_anywhere:X")
    _ = (dist_info / "entry_points.txt").write_text(
        f"[{ENTRY_POINT_GROUP}]\n" + "\n".join(lines) + "\n"
    )
    yield name
    _ = sys.modules.pop(name, None)

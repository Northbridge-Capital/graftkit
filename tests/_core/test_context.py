"""Loading the root, its settings and its extension."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from cli_interview_kit import CliError

from graftkit._core.context import Context
from graftkit._core.extension import extension_commands, load_extension
from graftkit._core.root import Repo

from builders import CORE


def test_outside_any_root() -> None:
    context = Context.load(None)
    assert context.root is None
    assert context.repo is None
    assert context.problems == ()


def test_invalid_config_is_a_problem_not_a_crash(graftkit_root: Callable[[str], Path]) -> None:
    root = graftkit_root("[cli]\n")
    context = Context.load(root)
    assert context.repo is None
    assert "exactly one of" in context.problems[0]


def test_core_root(graftkit_root: Callable[[str], Path]) -> None:
    context = Context.load(graftkit_root(CORE))
    assert context.repo is not None
    assert context.extension is None
    assert context.commands == ()


def test_extension_root(graftkit_root: Callable[[str], Path], extension_module: str) -> None:
    context = Context.load(graftkit_root('[cli]\nextension = "fake"\n'))
    assert context.extension is not None
    assert context.extension.name == "fake"
    assert [command.name for command in context.commands] == ["hello", "group"]


@pytest.mark.parametrize(
    ("attribute", "message"),
    [
        ("not-an-extension", "is not a graftkit.Extension"),
        ("clashing", "reserves: doctor"),
        ("wrong-name", "holds the extension `other`"),
        ("missing", "Cannot load extension `missing`"),
        ("broken", "Cannot load extension `broken`"),
        ("not-installed", "No extension `not-installed` is installed"),
    ],
)
def test_broken_extension(
    graftkit_root: Callable[[str], Path], extension_module: str, attribute: str, message: str
) -> None:
    context = Context.load(graftkit_root(f'[cli]\nextension = "{attribute}"\n'))
    assert context.repo is not None
    assert context.extension is None
    assert message in context.problems[0]


def test_no_extensions_installed() -> None:
    with pytest.raises(CliError, match=r"installed: none\)"):
        _ = load_extension("nothing-registered-under-this-name")


def test_extension_commands_receive_the_repo(
    graftkit_root: Callable[[str], Path], extension_module: str
) -> None:
    root = graftkit_root('[cli]\nextension = "fake"\n')
    extension = load_extension("fake")
    commands = extension_commands(extension, Repo.load(root))
    assert commands[0].name == "hello"

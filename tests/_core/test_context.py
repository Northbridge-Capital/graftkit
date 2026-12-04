"""Loading the root, its settings and its extension."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import NoReturn

import pytest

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
    root = graftkit_root('[cli]\ncore = "latest"\n')
    context = Context.load(root)
    assert context.repo is None
    assert "cli.core" in context.problems[0]


def test_a_root_with_neither_a_pin_nor_an_extension_says_how_to_add_one(
    graftkit_root: Callable[[str], Path],
) -> None:
    context = Context.load(graftkit_root(""))
    assert context.repo is not None
    assert "pins no core" in context.problems[0]
    assert "[project.entry-points" in context.problems[0]


def test_core_root(graftkit_root: Callable[[str], Path]) -> None:
    context = Context.load(graftkit_root(CORE))
    assert context.repo is not None
    assert context.extension is None
    assert context.commands == ()
    assert context.problems == ()


def test_extension_root(extension_root: Callable[..., Path]) -> None:
    context = Context.load(extension_root())
    assert context.extension is not None
    assert context.extension_name == "acme"
    assert [command.name for command in context.commands] == ["hello", "group"]


@pytest.mark.parametrize(
    ("target", "message"),
    [
        ("NOT_AN_EXTENSION", "is not a graftkit.Extension"),
        ("CLASHING", "reserves: doctor"),
        ("NO_SUCH_ATTRIBUTE", "Cannot load the extension"),
        ("no_such_module_anywhere:X", "(`uv sync`)?"),
    ],
)
def test_broken_extension(extension_root: Callable[..., Path], target: str, message: str) -> None:
    context = Context.load(extension_root(target))
    assert context.repo is not None
    assert context.extension is None
    assert message in context.problems[0]


def test_the_declared_target_is_loaded_not_another_installed_extension(
    extension_root: Callable[..., Path], extension_module: str
) -> None:
    root = extension_root()
    extension = load_extension(Repo.load(root).extension or _missing())
    commands = extension_commands(extension, Repo.load(root))
    assert commands[0].name == "hello"


def _missing() -> NoReturn:
    raise AssertionError("the root declares no extension")

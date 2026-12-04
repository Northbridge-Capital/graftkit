"""Loading extensions and building them from a package."""

from __future__ import annotations

import re
import textwrap
from collections.abc import Callable
from pathlib import Path

import pytest
from cli_interview_kit import CliError, Command

from graftkit import Extension, Repo
from graftkit._core.conformance import check_extension
from graftkit._core.extension import RESERVED
from graftkit.testing import assert_conformant, run

from builders import CORE


def _broken(make: Callable[[], tuple[Command, ...]]) -> Extension:
    return Extension(commands=lambda repo: make())


def _package(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, modules: dict[str, str]) -> str:
    # tmp_path's name is unique per test, so no two tests import the same package name.
    name = "pkg_" + "".join(c if c.isalnum() else "_" for c in tmp_path.name)
    commands = tmp_path / "site" / name / "commands"
    commands.mkdir(parents=True)
    _ = (commands.parent / "__init__.py").write_text("")
    _ = (commands / "__init__.py").write_text("")
    for module, source in modules.items():
        _ = (commands / f"{module}.py").write_text(textwrap.dedent(source))
    monkeypatch.syspath_prepend(str(tmp_path / "site"))
    return f"{name}.commands"


HELLO = """
    from graftkit import Command
    def command(repo):
        return Command(
            name="{name}", help="Say hello.", run=lambda i: i.console.print(repo.root.name)
        )
"""


@pytest.mark.parametrize(
    ("make", "problem"),
    [
        (
            lambda: (Command(name="x", help="X.", run=lambda i: None),) * 2,
            "declares commands twice: x",
        ),
        (
            lambda: (Command(name="doctor", help="Mine.", run=lambda i: None),),
            "uses names the core reserves: doctor",
        ),
        (lambda: (Command(name="x", help="X."),), "declares an invalid command"),
    ],
)
def test_a_broken_extension_is_reported_and_the_core_still_runs(
    make: Callable[[], tuple[Command, ...]], problem: str, graftkit_root: Callable[[str], Path]
) -> None:
    root = graftkit_root(CORE)
    extension = _broken(make)
    assert any(problem in message for message in check_extension(extension, Repo.load(root)))
    result = run(root, "doctor", extension=extension)
    assert result.code == 1
    assert problem in result.out + result.err


def test_from_package_collects_one_command_per_module(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, graftkit_root: Callable[[str], Path]
) -> None:
    package = _package(
        tmp_path,
        monkeypatch,
        {
            "say_hello": HELLO.format(name="say-hello"),
            "misnamed": HELLO.format(name="other"),
            "_helpers": "VALUE = 1\n",
        },
    )
    extension = Extension.from_package(package)
    root = graftkit_root(CORE)
    names = [command.name for command in extension.commands(Repo.load(root))]
    assert names == ["other", "say-hello"]
    assert check_extension(extension, Repo.load(root)) == [
        f"{package}.misnamed defines `other`; name it `misnamed`"
    ]
    result = run(root, "say-hello", extension=extension)
    assert result.code == 0
    assert root.name in result.out


def test_from_package_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, graftkit_root: Callable[[str], Path]
) -> None:
    package = _package(tmp_path, monkeypatch, {"empty": "X = 1\n"})
    repo = Repo.load(graftkit_root(CORE))
    with pytest.raises(CliError, match="defines no `command"):
        _ = Extension.from_package(package).commands(repo)
    assert "defines no `command" in check_extension(Extension.from_package(package), repo)[0]
    with pytest.raises(CliError, match="Cannot import `"):
        _ = Extension.from_package("missing_package.commands").commands(repo)
    empty = Extension(commands=lambda repo: ())
    assert check_extension(empty, repo) == ["the extension has no commands"]
    with pytest.raises(AssertionError, match="has no commands"):
        assert_conformant(empty, repo.root)


def test_a_command_module_must_build_a_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, graftkit_root: Callable[[str], Path]
) -> None:
    package = _package(tmp_path, monkeypatch, {"odd": "def command(repo):\n    return 42\n"})
    repo = Repo.load(graftkit_root(CORE))
    with pytest.raises(CliError, match=r"`.*\.odd\.command` returned int, not a Command"):
        _ = Extension.from_package(package).commands(repo)


def test_the_extension_guide_lists_every_reserved_name() -> None:
    guide = (Path(__file__).parents[2] / "docs" / "extending.md").read_text(encoding="utf-8")
    line = guide.split("Top-level names avoid the core's:", 1)[1].split("\n- ", 1)[0]
    assert set(re.findall(r"`([a-z-]+)`", line)) == RESERVED


def test_a_package_without_a_graftkit_folder_is_an_extension(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, graftkit_root: Callable[[str], Path]
) -> None:
    # The scaffold's `<package>/graftkit/` folder is a convention; any commands package works.
    package = _package(tmp_path, monkeypatch, {"say_hello": HELLO.format(name="say-hello")})
    assert "graftkit" not in package
    extension = Extension.from_package(package)
    assert check_extension(extension, Repo.load(graftkit_root(CORE))) == []

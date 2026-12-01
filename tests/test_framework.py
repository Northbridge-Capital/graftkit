from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import tomllib
from collections.abc import Callable
from pathlib import Path

import pytest
from cli_interview_kit import CliError, Command

from graftkit import Extension, Repo, __version__
from graftkit._core.app import build_app
from graftkit._core.conformance import check_commands, check_extension
from graftkit._core.context import Context
from graftkit.testing import Result, assert_conformant, run

from fake_sources import CORE


def test_core_commands_follow_the_standard() -> None:
    assert check_commands(build_app(Context.load(None)).commands) == []


@pytest.mark.parametrize(
    ("command", "problem"),
    [
        (Command(name="a--b", help="Fine.", run=lambda i: None), "lowercase words"),
        (Command(name="a", help="no capital.", run=lambda i: None), "capital letter"),
        (Command(name="a", help="No period", run=lambda i: None), "end with a period"),
        (Command(name="a", help="L" + "o" * 80 + ".", run=lambda i: None), "the limit is 80"),
    ],
)
def test_rules(command: Command, problem: str) -> None:
    problems = check_commands([command])
    assert any(problem in message for message in problems), problems


def test_nested_options_are_checked() -> None:
    from cli_interview_kit import Option

    leaf = Command(
        name="leaf",
        help="A leaf.",
        options=(Option(dest="x", help="lowercase"),),
        run=lambda i: None,
    )
    group = Command(name="a", help="A group.", subcommands=(leaf,))
    assert any("`a leaf` option `x`" in message for message in check_commands([group]))


def _broken(make: Callable[[], tuple[Command, ...]]) -> Extension:
    return Extension(name="broken", commands=lambda repo: make())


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
    root = graftkit_root('[cli]\nextension = "broken"\n')
    extension = _broken(make)
    assert any(problem in message for message in check_extension(extension, Repo.load(root)))
    result = run(root, "doctor", extension=extension)
    assert result.code == 1
    assert problem in result.out + result.err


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
    extension = Extension.from_package("acme", package)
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
        _ = Extension.from_package("acme", package).commands(repo)
    assert (
        "defines no `command" in check_extension(Extension.from_package("acme", package), repo)[0]
    )
    with pytest.raises(CliError, match="Cannot import `"):
        _ = Extension.from_package("acme", "missing_package.commands").commands(repo)
    empty = Extension(name="acme", commands=lambda repo: ())
    assert check_extension(empty, repo) == ["extension `acme` has no commands"]
    with pytest.raises(AssertionError, match="has no commands"):
        assert_conformant(empty, repo.root)


def _project(tmp_path: Path) -> Path:
    project = tmp_path / "acme-tools"
    (project / "src" / "acme_tools").mkdir(parents=True)
    _ = (project / "src" / "acme_tools" / "__init__.py").write_text("")
    _ = (project / "pyproject.toml").write_text(
        '[project]\nname = "acme-tools"\nversion = "0.1.0"\n\n'
        '[dependency-groups]\ndev = ["pytest>=8"]\n'
    )
    _ = (project / "graftkit.toml").write_text("# mine\n" + CORE)
    return project


def test_extension_new_scaffolds_a_working_conformant_extension(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _project(tmp_path)
    result = run(project, "extension", "new", "--yes")
    assert result.code == 0, result.err
    pyproject = tomllib.loads((project / "pyproject.toml").read_text())
    assert pyproject["project"]["entry-points"]["graftkit.extensions"] == {
        "acme-tools": "acme_tools.graftkit:EXTENSION"
    }
    assert f"graftkit~={__version__}" in pyproject["dependency-groups"]["dev"]
    assert "tool" not in pyproject
    config = (project / "graftkit.toml").read_text()
    assert "# mine" in config
    assert tomllib.loads(config)["cli"] == {"extension": "acme-tools"}

    # The generated tests pass, run by pytest with this package's plugin.
    env = {**os.environ, "PYTHONPATH": str(project / "src")}
    tests = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/graftkit"],
        cwd=project,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert tests.returncode == 0, tests.stdout + tests.stderr
    assert "2 passed" in tests.stdout

    again = run(project, "extension", "new", "--yes")
    assert again.code == 1
    assert "exist already" in again.err


@pytest.mark.parametrize(
    ("setup", "package", "message"),
    [
        ("no-root", "acme_tools", "inside a repository"),
        ("no-pyproject", "acme_tools", "add pyproject.toml"),
        ("root", "nope", "not found under src/"),
    ],
)
def test_extension_new_errors(tmp_path: Path, setup: str, package: str, message: str) -> None:
    project = _project(tmp_path)
    if setup == "no-pyproject":
        (project / "pyproject.toml").unlink()
    root: Path | None = None if setup == "no-root" else project
    args = ["extension", "new", "--name", "acme", "--package", package, "--yes"]
    result: Result = run(root, *args)
    assert result.code == 1
    assert message in result.err


def test_extension_new_validates_answers(tmp_path: Path) -> None:
    project = _project(tmp_path)
    assert run(project, "extension", "new", "--name", "Bad", "--yes").code != 0
    assert run(project, "extension", "new", "--package", "1bad", "--yes").code != 0


def test_extension_check(graftkit_root: Callable[[str], Path], extension_module: str) -> None:
    del extension_module
    assert run(graftkit_root('[cli]\nextension = "fake"\n'), "extension", "check").code == 0
    result = run(graftkit_root(CORE), "extension", "check")
    assert result.code == 1
    assert "names no [cli] extension" in result.err
    bad = Extension(name="fake", commands=lambda repo: (Command(name="x", help="no", run=print),))
    result = run(graftkit_root('[cli]\nextension = "fake"\n'), "extension", "check", extension=bad)
    assert result.code == 1
    assert "2 conformance problem(s)" in result.err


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


def test_extension_new_checks_pyproject_before_writing(tmp_path: Path) -> None:
    project = _project(tmp_path)
    _ = (project / "pyproject.toml").write_text("[tool.other]\nx = 1\n")
    result = run(project, "extension", "new", "--name", "acme", "--package", "acme_tools", "--yes")
    assert result.code == 1
    assert "no [project] table" in result.err
    assert not (project / "src" / "acme_tools" / "graftkit").exists()
    _ = (project / "pyproject.toml").write_text("[broken\n")
    result = run(project, "extension", "new", "--name", "acme", "--package", "acme_tools", "--yes")
    assert "not valid TOML" in result.err

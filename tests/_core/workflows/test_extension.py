"""``extension new`` and ``extension check``."""

from __future__ import annotations

import os
import subprocess
import sys
import tomllib
from collections.abc import Callable
from pathlib import Path

import pytest
from cli_interview_kit import Command

from graftkit import Extension, __version__
from graftkit.testing import Result, run

from builders import CORE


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
    for flag, value in (("--name", "Bad"), ("--package", "1bad")):
        result = run(project, "extension", "new", flag, value, "--yes")
        assert result.code == 1
        assert f"{flag} '{value}'" in result.err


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

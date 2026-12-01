"""Finding the root and delegating to the version it pins."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from graftkit import __version__
from graftkit._core import launcher
from graftkit._core.launcher import DELEGATED_ENV, main
from graftkit._core.root import ROOT_ENV


class Recorder:
    """A runner that records what would have been run."""

    def __init__(self, code: int = 0) -> None:
        self.calls: list[tuple[list[str], dict[str, str]]] = []
        self.code = code

    def __call__(self, command: Sequence[str], env: Mapping[str, str]) -> int:
        self.calls.append((list(command), dict(env)))
        return self.code


def _all_tools(name: str) -> str:
    return f"/usr/bin/{name}"


@pytest.fixture
def tools(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(launcher.shutil, "which", _all_tools)


def test_outside_a_root_runs_the_global_commands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    runner = Recorder()
    assert main(["describe"], runner) == 0
    assert runner.calls == []
    assert "graftkit doctor" in capsys.readouterr().out


@pytest.mark.usefixtures("tools")
def test_core_root_pinned_elsewhere_delegates_to_uvx(
    graftkit_root: Callable[[str], Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    root = graftkit_root('[cli]\ncore = "9.9.9"\n')
    monkeypatch.chdir(root)
    runner = Recorder(code=7)
    assert main(["doctor"], runner) == 7
    [(command, env)] = runner.calls
    assert command == ["uvx", "--from", "graftkit==9.9.9", "graftkit", "doctor"]
    assert env[DELEGATED_ENV] == "1"
    assert env[ROOT_ENV] == str(root.resolve())


def test_core_root_pinned_to_this_version_runs_here(
    graftkit_root: Callable[[str], Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(graftkit_root(f'[cli]\ncore = "{__version__}"\n'))
    runner = Recorder()
    assert main(["describe"], runner) == 0
    assert runner.calls == []


@pytest.mark.usefixtures("tools")
def test_extension_root_delegates_to_its_environment(
    graftkit_root: Callable[[str], Path], monkeypatch: pytest.MonkeyPatch, extension_module: str
) -> None:
    root = graftkit_root('[cli]\nextension = "fake"\n')
    monkeypatch.chdir(root)
    runner = Recorder()
    _ = main(["--root", str(root), "hello"], runner)
    [(command, _env)] = runner.calls
    expected = ["uv", "run", "--project", str(root.resolve()), "--frozen", "graftkit", "hello"]
    assert command == expected


def test_extension_root_inside_its_environment_runs_the_extension(
    graftkit_root: Callable[[str], Path],
    monkeypatch: pytest.MonkeyPatch,
    extension_module: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = graftkit_root('[cli]\nextension = "fake"\n')
    monkeypatch.setattr(sys, "prefix", str(root / ".venv"))
    runner = Recorder()
    assert main([f"--root={root}", "hello", "--yes"], runner) == 0
    assert runner.calls == []
    assert f"hello world from {root.name}" in capsys.readouterr().out


def test_never_delegates_twice(
    graftkit_root: Callable[[str], Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(graftkit_root('[cli]\ncore = "9.9.9"\n'))
    monkeypatch.setenv(DELEGATED_ENV, "1")
    runner = Recorder()
    assert main(["describe"], runner) == 0
    assert runner.calls == []


def test_missing_uv_is_reported(
    graftkit_root: Callable[[str], Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(graftkit_root('[cli]\ncore = "9.9.9"\n'))
    monkeypatch.setattr(launcher.shutil, "which", lambda name: None)
    assert main(["describe"], Recorder()) == 1
    assert "install uv" in capsys.readouterr().err


def test_invalid_config_runs_here_with_a_warning(
    graftkit_root: Callable[[str], Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(graftkit_root("[cli]\n"))
    runner = Recorder()
    assert main(["describe"], runner) == 0
    assert runner.calls == []
    assert "Only core commands are available" in capsys.readouterr().err


@pytest.mark.parametrize("args", [["--root"], ["--root", "/no/such/root"]])
def test_bad_root_argument(args: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    assert main(args, Recorder()) == 1
    assert capsys.readouterr().err


def test_run_delegated_returns_the_exit_code() -> None:
    assert launcher.run_delegated([sys.executable, "-c", "raise SystemExit(3)"], {}) == 3


def test_run_delegated_interrupted(monkeypatch: pytest.MonkeyPatch) -> None:
    def interrupt(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        raise KeyboardInterrupt

    monkeypatch.setattr(launcher.subprocess, "run", interrupt)
    assert launcher.run_delegated(["anything"], {}) == 130


def test_custom_project_environment_counts_as_inside(
    graftkit_root: Callable[[str], Path],
    monkeypatch: pytest.MonkeyPatch,
    extension_module: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    del extension_module
    root = graftkit_root('[cli]\nextension = "fake"\n')
    monkeypatch.setenv("UV_PROJECT_ENVIRONMENT", "build/env")
    monkeypatch.setattr(sys, "prefix", str(root / "build" / "env"))
    runner = Recorder()
    assert main([f"--root={root}", "hello", "--yes"], runner) == 0
    assert runner.calls == []
    assert "hello world" in capsys.readouterr().out

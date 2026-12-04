"""Finding the root and delegating to the version it pins."""

from __future__ import annotations

import shutil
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
    monkeypatch.setattr(shutil, "which", _all_tools)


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
    assert command == ["/usr/bin/uvx", "--from", "graftkit==9.9.9", "graftkit", "doctor"]
    assert env[DELEGATED_ENV] == "1"
    assert env[ROOT_ENV] == str(root.resolve())


@pytest.mark.usefixtures("tools")
def test_an_older_pin_that_rejects_the_command_says_how_to_move_it(
    graftkit_root: Callable[[str], Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = graftkit_root('[cli]\ncore = "0.0.1"\n')
    monkeypatch.chdir(root)
    assert main(["org", "repos"], Recorder(code=2)) == 2
    err = " ".join(capsys.readouterr().err.split())
    assert "pins graftkit 0.0.1, older than the" in err
    assert f'[cli] core = "{__version__}" in graftkit.toml' in err


@pytest.mark.usefixtures("tools")
@pytest.mark.parametrize(("pin", "code"), [("0.0.1", 1), ("9.9.9", 2)])
def test_no_pin_hint_unless_an_older_pin_rejects_the_usage(
    graftkit_root: Callable[[str], Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    pin: str,
    code: int,
) -> None:
    monkeypatch.chdir(graftkit_root(f'[cli]\ncore = "{pin}"\n'))
    assert main(["org", "repos"], Recorder(code=code)) == code
    assert "move the pin" not in capsys.readouterr().err


def test_core_root_pinned_to_this_version_runs_here(
    graftkit_root: Callable[[str], Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(graftkit_root(f'[cli]\ncore = "{__version__}"\n'))
    runner = Recorder()
    assert main(["describe"], runner) == 0
    assert runner.calls == []


@pytest.mark.usefixtures("tools")
def test_extension_root_delegates_to_its_environment(
    extension_root: Callable[..., Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    root = extension_root()
    monkeypatch.chdir(root)
    runner = Recorder()
    _ = main(["--root", str(root), "hello"], runner)
    [(command, _env)] = runner.calls
    expected = [
        "/usr/bin/uv",
        "run",
        "--project",
        str(root.resolve()),
        "--frozen",
        "graftkit",
        "hello",
    ]
    assert command == expected


def test_extension_root_inside_its_environment_runs_the_extension(
    extension_root: Callable[..., Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = extension_root()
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
    monkeypatch.setattr(shutil, "which", lambda name: None)
    assert main(["describe"], Recorder()) == 1
    assert "Install uv" in capsys.readouterr().err


def test_invalid_config_runs_here_with_a_warning(
    graftkit_root: Callable[[str], Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(graftkit_root('[cli]\ncore = "latest"\n'))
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

    monkeypatch.setattr(subprocess, "run", interrupt)
    assert launcher.run_delegated(["anything"], {}) == 130


def test_custom_project_environment_counts_as_inside(
    extension_root: Callable[..., Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = extension_root()
    monkeypatch.setenv("UV_PROJECT_ENVIRONMENT", "build/env")
    monkeypatch.setattr(sys, "prefix", str(root / "build" / "env"))
    runner = Recorder()
    assert main([f"--root={root}", "hello", "--yes"], runner) == 0
    assert runner.calls == []
    assert "hello world" in capsys.readouterr().out


def test_a_root_that_declares_an_extension_and_pins_a_core_runs_here_with_a_warning(
    extension_root: Callable[..., Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = extension_root()
    _ = (root / "graftkit.toml").write_text('[cli]\ncore = "9.9.9"\n', encoding="utf-8")
    monkeypatch.chdir(root)
    runner = Recorder()
    assert main(["describe"], runner) == 0
    assert runner.calls == []
    assert "remove [cli] core" in capsys.readouterr().err


def test_a_root_without_a_pin_or_an_extension_runs_here_and_says_so(
    graftkit_root: Callable[[str], Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(graftkit_root(""))
    runner = Recorder()
    assert main(["describe"], runner) == 0
    assert runner.calls == []
    assert "pins no core" in capsys.readouterr().err

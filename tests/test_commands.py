from __future__ import annotations

import json
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from graftkit.app import build_app
from graftkit.commands import doctor
from graftkit.context import Context
from graftkit.workflows import doctor as doctor_workflow


def _app(context: Context, which: Callable[[str], str | None]) -> Callable[[list[str]], int]:
    """Build the app with a replaced ``doctor`` PATH lookup and return its ``main``."""
    app = build_app(context)
    commands = tuple(
        doctor.command(context, which, _logged_in) if command.name == "doctor" else command
        for command in app.commands
    )
    return app.model_copy(update={"commands": commands}).main


def _logged_in(which: Callable[[str], str | None]) -> doctor_workflow.Check:
    return doctor_workflow.Check(name="gh", ok=True, detail="logged in")


def _python_only(name: str) -> str | None:
    return sys.executable


def test_describe_json_lists_core_and_extension_commands(
    make_root: Callable[[str], Path], extension_module: str, capsys: pytest.CaptureFixture[str]
) -> None:
    root = make_root('[cli]\nextension = "fake"\n')
    assert build_app(Context.load(root)).main(["describe", "--json"]) == 0
    document = json.loads(capsys.readouterr().out)
    assert document["root"] == str(root.resolve())
    assert document["extension"] == "fake"
    by_command = {entry["command"]: entry for entry in document["commands"]}
    commands = list(by_command)
    assert commands[:3] == [
        "graftkit describe",
        "graftkit doctor",
        "graftkit extension new",
    ]
    assert commands[-2:] == ["graftkit hello", "graftkit group leaf"]
    assert {"graftkit skills sync", "graftkit skills new"} <= set(commands)
    assert by_command["graftkit describe"]["origin"] == "core"
    hello = by_command["graftkit hello"]
    assert hello["origin"] == "fake"
    assert hello["interview"]["command"] == "graftkit hello --yes"
    assert hello["interview"]["questions"][0]["key"] == "name"
    assert by_command["graftkit doctor"]["interview"] is None


def test_describe_json_outside_a_root(capsys: pytest.CaptureFixture[str]) -> None:
    assert build_app(Context.load(None)).main(["describe", "--json"]) == 0
    document = json.loads(capsys.readouterr().out)
    assert document["root"] is None
    assert document["extension"] is None


def test_doctor_passes_in_a_core_root(
    make_root: Callable[[str], Path], capsys: pytest.CaptureFixture[str]
) -> None:
    run = _app(Context.load(make_root('[cli]\ncore = "0.1.0"\n')), _python_only)
    assert run(["doctor"]) == 0
    assert "none (core 0.1.0)" in capsys.readouterr().out


def test_doctor_reports_the_extension(
    make_root: Callable[[str], Path], extension_module: str, capsys: pytest.CaptureFixture[str]
) -> None:
    root = make_root('[cli]\nextension = "fake"\n')
    assert _app(Context.load(root), _python_only)(["doctor"]) == 0
    assert "fake" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("content", "failed"),
    [("[cli]\n", "graftkit.toml"), ('[cli]\nextension = "nb-not-installed"\n', "extension")],
)
def test_doctor_fails_on_a_broken_root(
    make_root: Callable[[str], Path],
    capsys: pytest.CaptureFixture[str],
    content: str,
    failed: str,
) -> None:
    assert _app(Context.load(make_root(content)), _python_only)(["doctor"]) == 1
    assert f"doctor found problems: {failed}" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("which", "detail"),
    [(lambda name: None, "Not on the PATH"), (lambda name: "/no/such/tool", "does not run")],
)
def test_doctor_fails_without_tools(
    which: Callable[[str], str | None], detail: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _app(Context.load(None), which)(["doctor"]) == 1
    assert detail in capsys.readouterr().out


def test_gh_check(monkeypatch: pytest.MonkeyPatch) -> None:
    import subprocess

    check = doctor_workflow.check_github
    assert not check(lambda name: None).ok

    def status(code: int) -> Callable[..., subprocess.CompletedProcess[str]]:
        return lambda *a, **k: subprocess.CompletedProcess([], code, stdout="", stderr="")

    monkeypatch.setattr(doctor_workflow.subprocess, "run", status(0))
    assert check(lambda name: "/bin/gh").detail == "logged in"
    monkeypatch.setattr(doctor_workflow.subprocess, "run", status(1))
    assert "gh auth login" in check(lambda name: "/bin/gh").detail

    def broken(*args: object, **kwargs: object) -> None:
        raise OSError("no")

    monkeypatch.setattr(doctor_workflow.subprocess, "run", broken)
    assert "does not run" in check(lambda name: "/bin/gh").detail

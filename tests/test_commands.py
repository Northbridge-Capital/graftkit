from __future__ import annotations

import json
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from graftkit import __version__
from graftkit._core.workflows import doctor as doctor_workflow
from graftkit.testing import run

from fake_sources import CORE


@pytest.fixture
def tools(monkeypatch: pytest.MonkeyPatch) -> Callable[[Callable[[str], str | None]], None]:
    """Return a setter for what ``doctor`` finds on the PATH; ``gh`` is logged in."""
    logged_in = doctor_workflow.Check(name="gh", ok=True, detail="logged in")
    monkeypatch.setattr(doctor_workflow, "check_github", lambda: logged_in)

    def use(which: Callable[[str], str | None]) -> None:
        monkeypatch.setattr(doctor_workflow.shutil, "which", which)

    use(lambda name: sys.executable)
    return use


@pytest.mark.usefixtures("extension_module")
def test_describe_json_lists_core_and_extension_commands(
    graftkit_root: Callable[[str], Path],
) -> None:
    root = graftkit_root('[cli]\nextension = "fake"\n')
    result = run(root, "describe", "--json")
    assert result.code == 0
    document = json.loads(result.out)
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


def test_describe_json_outside_a_root() -> None:
    document = json.loads(run(None, "describe", "--json").out)
    assert document["root"] is None
    assert document["extension"] is None


@pytest.mark.usefixtures("tools")
def test_doctor_passes_in_a_core_root(graftkit_root: Callable[[str], Path]) -> None:
    result = run(graftkit_root(CORE), "doctor")
    assert result.code == 0
    assert f"none (core {__version__})" in result.out


@pytest.mark.usefixtures("tools", "extension_module")
def test_doctor_reports_the_extension(graftkit_root: Callable[[str], Path]) -> None:
    root = graftkit_root('[cli]\nextension = "fake"\n')
    result = run(root, "doctor")
    assert result.code == 0
    assert "fake" in result.out


@pytest.mark.parametrize(
    ("content", "failed"),
    [("[cli]\n", "graftkit.toml"), ('[cli]\nextension = "not-installed"\n', "extension")],
)
@pytest.mark.usefixtures("tools")
def test_doctor_fails_on_a_broken_root(
    graftkit_root: Callable[[str], Path], content: str, failed: str
) -> None:
    result = run(graftkit_root(content), "doctor")
    assert result.code == 1
    assert f"doctor found problems: {failed}" in result.err


@pytest.mark.parametrize(
    ("which", "detail"),
    [(lambda name: None, "Not on the PATH"), (lambda name: "/no/such/tool", "does not run")],
)
def test_doctor_fails_without_tools(
    which: Callable[[str], str | None],
    detail: str,
    tools: Callable[[Callable[[str], str | None]], None],
) -> None:
    tools(which)
    result = run(None, "doctor")
    assert result.code == 1
    assert detail in result.out


def test_gh_check(monkeypatch: pytest.MonkeyPatch) -> None:
    import subprocess

    check = doctor_workflow.check_github
    monkeypatch.setattr(doctor_workflow.shutil, "which", lambda name: None)
    assert not check().ok
    monkeypatch.setattr(doctor_workflow.shutil, "which", lambda name: "/bin/gh")

    def status(code: int) -> Callable[..., subprocess.CompletedProcess[str]]:
        return lambda *a, **k: subprocess.CompletedProcess([], code, stdout="", stderr="")

    monkeypatch.setattr(doctor_workflow.subprocess, "run", status(0))
    assert check().detail == "logged in"
    monkeypatch.setattr(doctor_workflow.subprocess, "run", status(1))
    assert "gh auth login" in check().detail

    def broken(*args: object, **kwargs: object) -> None:
        raise OSError("no")

    monkeypatch.setattr(doctor_workflow.subprocess, "run", broken)
    assert "does not run" in check().detail

"""``doctor``: the tools and the root."""

from __future__ import annotations

import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from graftkit import __version__
from graftkit._core.workflows import doctor as doctor_workflow
from graftkit.testing import run

from builders import CORE


@pytest.fixture
def tools(monkeypatch: pytest.MonkeyPatch) -> Callable[[Callable[[str], str | None]], None]:
    """Return a setter for what ``doctor`` finds on the PATH; ``gh`` is logged in."""
    logged_in = doctor_workflow.Check(name="gh", result="ok", detail="logged in")
    monkeypatch.setattr(doctor_workflow, "check_github", lambda: logged_in)

    def use(which: Callable[[str], str | None]) -> None:
        monkeypatch.setattr(shutil, "which", which)

    use(lambda name: sys.executable)
    return use


@pytest.mark.usefixtures("tools")
def test_doctor_passes_in_a_core_root(graftkit_root: Callable[[str], Path]) -> None:
    result = run(graftkit_root(CORE), "doctor")
    assert result.code == 0
    assert f"none (core {__version__})" in result.out


@pytest.mark.usefixtures("tools")
def test_doctor_reports_the_extension(extension_root: Callable[..., Path]) -> None:
    result = run(extension_root(), "doctor")
    assert result.code == 0
    assert "acme, 2 command(s)" in result.out


@pytest.mark.usefixtures("tools")
def test_doctor_fails_on_an_extension_that_does_not_load(
    extension_root: Callable[..., Path],
) -> None:
    result = run(extension_root("no_such_module_anywhere:X"), "doctor")
    assert result.code == 1
    assert "doctor found problems: extension" in result.err


@pytest.mark.parametrize(
    ("content", "failed"),
    [('[cli]\ncore = "latest"\n', "graftkit.toml"), ("", "extension")],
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
    [(lambda name: None, "is not on the PATH"), (lambda name: "/no/such/tool", "did not run")],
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
    check = doctor_workflow.check_github
    monkeypatch.setattr(shutil, "which", lambda name: None)
    assert check().result == "failed"
    monkeypatch.setattr(shutil, "which", lambda name: "/bin/gh")

    def status(code: int) -> Callable[..., subprocess.CompletedProcess[bytes]]:
        return lambda *a, **k: subprocess.CompletedProcess([], code, stdout=b"", stderr=b"")

    monkeypatch.setattr(subprocess, "run", status(0))
    assert check().detail == "logged in"
    monkeypatch.setattr(subprocess, "run", status(1))
    assert "gh auth login" in check().detail

    def broken(*args: object, **kwargs: object) -> None:
        raise OSError("no")

    monkeypatch.setattr(subprocess, "run", broken)
    assert "did not run" in check().detail


@pytest.mark.usefixtures("tools")
def test_doctor_warns_about_a_readme_without_the_for_agents_section(
    graftkit_root: Callable[[str], Path],
) -> None:
    root = graftkit_root(CORE)
    _ = (root / "README.md").write_text("# tools\n")
    result = run(root, "doctor")
    assert result.code == 0, result.err
    assert "warning" in result.out
    assert "For agents" in result.out
    section = "- **Provides:** a.\n- **Concepts:** b.\n- **Entry points:** c.\n"
    _ = (root / "README.md").write_text(f"# tools\n\n## For agents\n\n{section}")
    assert "has the For agents section" in run(root, "doctor").out


@pytest.mark.usefixtures("tools")
def test_doctor_warns_about_a_root_without_a_readme(graftkit_root: Callable[[str], Path]) -> None:
    result = run(graftkit_root(CORE), "doctor")
    assert result.code == 0, result.err
    assert "no README.md" in result.out


@pytest.mark.usefixtures("tools")
def test_doctor_fails_on_an_invalid_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GRAFTKIT_ORGANISATION", "not an org/")
    result = run(None, "doctor")
    assert result.code == 1
    assert "doctor found problems: settings" in result.err

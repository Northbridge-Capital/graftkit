"""The doctor workflow: check the tools the CLI needs and the root it runs in."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Literal

from pydantic import Field

from graftkit._core.conformance import check_extension
from graftkit._core.context import Context
from graftkit._core.github import GH_INSTALL
from graftkit._core.identity import CONFIG_FILE
from graftkit._core.models import FrozenModel
from graftkit._core.readme import README_FILE, convention_problem

Result = Literal["ok", "warning", "failed"]
"""A check's outcome; a warning is reported but does not fail ``doctor``."""


class Check(FrozenModel):
    """The outcome of one check."""

    name: str = Field(description="What was checked.")
    result: Result = Field(description="Whether it passed, warned or failed.")
    detail: str = Field(description="What was found, or how to fix it.")


def run_checks(context: Context) -> list[Check]:
    """Check the tools the CLI needs and the root it runs in."""
    return [
        check_tool("uv", "Install it from https://docs.astral.sh/uv/."),
        check_tool("git", "Install git."),
        check_github(),
        *_root_checks(context),
        *([_readme_check(context.root)] if context.root else []),
    ]


def check_tool(name: str, fix: str) -> Check:
    """Check that a program is on the PATH and report its version."""
    path = shutil.which(name)
    if path is None:
        return Check(name=name, result="failed", detail=f"Not on the PATH. {fix}")
    try:
        result = subprocess.run(  # noqa: S603 -- a resolved path, fixed arguments
            [path, "--version"], capture_output=True, text=True, check=False, timeout=10
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return Check(name=name, result="failed", detail=f"{path} does not run: {error}.")
    outcome: Result = "ok" if result.returncode == 0 else "failed"
    return Check(name=name, result=outcome, detail=result.stdout.strip() or path)


def check_github() -> Check:
    """Check that ``gh`` is installed and logged in: the only way the CLI reaches GitHub."""
    gh = shutil.which("gh")
    if gh is None:
        return Check(name="gh", result="failed", detail=f"Not on the PATH. {GH_INSTALL}")
    try:
        result = subprocess.run(  # noqa: S603 -- a resolved path, fixed arguments
            [gh, "auth", "status"], capture_output=True, text=True, check=False, timeout=20
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return Check(name="gh", result="failed", detail=f"{gh} does not run: {error}.")
    if result.returncode != 0:
        return Check(name="gh", result="failed", detail="Not logged in; run `gh auth login`.")
    return Check(name="gh", result="ok", detail="logged in")


def _root_checks(context: Context) -> list[Check]:
    """Check the root's configuration and extension."""
    if context.root is None:
        return [Check(name="root", result="ok", detail=f"No {CONFIG_FILE}: core commands only.")]
    checks = [Check(name="root", result="ok", detail=str(context.root))]
    problems = " ".join(context.problems)
    if context.repo is None:
        return [*checks, Check(name=CONFIG_FILE, result="failed", detail=problems)]
    checks.append(Check(name=CONFIG_FILE, result="ok", detail="valid"))
    spec = context.repo.config.cli.extension
    if spec is None:
        core = context.repo.config.cli.core
        checks.append(Check(name="extension", result="ok", detail=f"none (core {core})"))
        return checks
    if context.extension is None:
        return [*checks, Check(name="extension", result="failed", detail=problems)]
    detail = f"{context.extension.name}, {len(context.commands)} command(s)"
    checks.append(Check(name="extension", result="ok", detail=detail))
    violations = check_extension(context.extension, context.repo)
    detail = "; ".join(violations) if violations else "follows the command standard"
    outcome: Result = "failed" if violations else "ok"
    return [*checks, Check(name="conformance", result=outcome, detail=detail)]


def _readme_check(root: Path) -> Check:
    """Check the root's README against the For agents convention; a miss only warns."""
    path = root / README_FILE
    text = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else None
    problem = convention_problem(text)
    if problem is None:
        return Check(name=README_FILE, result="ok", detail="has the For agents section")
    return Check(name=README_FILE, result="warning", detail=problem)

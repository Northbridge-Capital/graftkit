"""The doctor workflow: check the tools the CLI needs and the root it runs in."""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Callable

from pydantic import BaseModel, ConfigDict, Field

from graftkit.conformance import check_extension
from graftkit.context import Context
from graftkit.identity import CONFIG_FILE
from graftkit.skills.fetch import GH_INSTALL


class Check(BaseModel):
    """The outcome of one check."""

    model_config = ConfigDict(frozen=True)

    name: str = Field(description="What was checked.")
    ok: bool = Field(description="Whether it passed.")
    detail: str = Field(description="What was found, or how to fix it.")


GithubCheck = Callable[[Callable[[str], str | None]], Check]


def run_checks(
    context: Context,
    which: Callable[[str], str | None] = shutil.which,
    github: GithubCheck | None = None,
) -> list[Check]:
    """Check the tools the CLI needs and the root it runs in."""
    return [
        check_tool("uv", which, "Install it from https://docs.astral.sh/uv/."),
        check_tool("git", which, "Install git."),
        (github or check_github)(which),
        *_root_checks(context),
    ]


def check_tool(name: str, which: Callable[[str], str | None], fix: str) -> Check:
    """Check that a program is on the PATH and report its version."""
    path = which(name)
    if path is None:
        return Check(name=name, ok=False, detail=f"Not on the PATH. {fix}")
    try:
        result = subprocess.run(  # noqa: S603 -- a resolved path, fixed arguments
            [path, "--version"], capture_output=True, text=True, check=False, timeout=10
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return Check(name=name, ok=False, detail=f"{path} does not run: {error}.")
    return Check(name=name, ok=result.returncode == 0, detail=result.stdout.strip() or path)


def check_github(which: Callable[[str], str | None]) -> Check:
    """Check that ``gh`` is installed and logged in: the only way the CLI reaches GitHub."""
    gh = which("gh")
    if gh is None:
        return Check(name="gh", ok=False, detail=f"Not on the PATH. {GH_INSTALL}")
    try:
        result = subprocess.run(  # noqa: S603 -- a resolved path, fixed arguments
            [gh, "auth", "status"], capture_output=True, text=True, check=False, timeout=20
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return Check(name="gh", ok=False, detail=f"{gh} does not run: {error}.")
    if result.returncode != 0:
        return Check(name="gh", ok=False, detail="Not logged in; run `gh auth login`.")
    return Check(name="gh", ok=True, detail="logged in")


def _root_checks(context: Context) -> list[Check]:
    """Check the root's configuration and extension."""
    if context.root is None:
        return [Check(name="root", ok=True, detail="No graftkit.toml: global commands only.")]
    checks = [Check(name="root", ok=True, detail=str(context.root))]
    problems = " ".join(context.problems)
    if context.repo is None:
        return [*checks, Check(name=CONFIG_FILE, ok=False, detail=problems)]
    checks.append(Check(name=CONFIG_FILE, ok=True, detail="valid"))
    spec = context.repo.config.cli.extension
    if spec is None:
        core = context.repo.config.cli.core
        checks.append(Check(name="extension", ok=True, detail=f"none (core {core})"))
        return checks
    if context.extension is None:
        return [*checks, Check(name="extension", ok=False, detail=problems)]
    detail = f"{context.extension.name}, {len(context.commands)} command(s)"
    checks.append(Check(name="extension", ok=True, detail=detail))
    problems = check_extension(context.extension, context.repo)
    detail = "; ".join(problems) if problems else "follows the command standard"
    return [*checks, Check(name="conformance", ok=not problems, detail=detail)]

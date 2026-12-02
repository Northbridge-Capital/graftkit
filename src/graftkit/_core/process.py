"""Running git and the GitHub CLI: their output, or a ``CliError`` naming the command and why."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from cli_interview_kit import CliError

from graftkit._core.github import GH_INSTALL

_TIMEOUT_SECONDS = 600  # a clone or push of a large repository can take minutes


def run_program(program: str, *args: str, cwd: Path | None = None) -> str:
    """Run git or gh, returning its output, or fail with its message."""
    path = shutil.which(program)
    if path is None:
        hint = GH_INSTALL if program == "gh" else "Install git."
        raise CliError(f"`{program}` is not on the PATH. {hint}")
    try:
        result = subprocess.run(  # noqa: S603 -- a resolved path, arguments from code
            [path, *args],
            capture_output=True,
            text=True,
            check=False,
            cwd=cwd,
            timeout=_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise CliError(f"`{program} {args[0]}` did not run: {error}.") from error
    if result.returncode != 0:
        message = (result.stderr or result.stdout).strip() or "no output"
        raise CliError(f"`{program} {args[0]}` failed: {message}")
    return result.stdout

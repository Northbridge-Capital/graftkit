"""Running git, gh and uv: their output, or a ``CliError`` naming the command and why."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

from cli_interview_kit import CliError

UV_INSTALL = "Install uv from https://docs.astral.sh/uv/."
_INSTALL = {
    "gh": "Install the GitHub CLI (https://cli.github.com) and run `gh auth login`.",
    "git": "Install git.",
    "uv": UV_INSTALL,
}
_TIMEOUT_SECONDS = 600.0  # a clone, a push or a release tarball can take minutes
_HTTP_STATUS = re.compile(r"HTTP (\d{3})")
_HINTS = {
    "401": "is `gh` logged in? Run `gh auth status`",
    "403": "rate limited, or no access; run `gh auth status`",
    "404": "does it exist, and can your `gh` login read it?",
}


class ProgramUnavailable(CliError):
    """A program is not on the PATH, or did not start or finish."""


def run_program(
    program: str, *args: str, cwd: Path | None = None, timeout: float = _TIMEOUT_SECONDS
) -> bytes:
    """Run git, gh or uv; return its stdout, or fail naming the command and why it failed."""
    path = shutil.which(program)
    if path is None:
        hint = _INSTALL.get(program, "")
        raise ProgramUnavailable(f"`{program}` is not on the PATH. {hint}".strip())
    command = _name(program, args)
    try:
        result = subprocess.run(  # noqa: S603 -- a resolved path, arguments from code
            [path, *args], capture_output=True, check=False, cwd=cwd, timeout=timeout
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ProgramUnavailable(f"`{command}` did not run: {error}.") from error
    if result.returncode != 0:
        output = result.stderr or result.stdout
        message = output.decode(errors="replace").strip() or "no output"
        status = _HTTP_STATUS.search(message)
        hint = f" ({_HINTS[status.group(1)]})" if status and status.group(1) in _HINTS else ""
        raise CliError(f"`{command}` failed: {message}{hint}.")
    return result.stdout


def _name(program: str, args: tuple[str, ...]) -> str:
    """Return how a failure names a command: the program and up to two leading words."""
    words: list[str] = []
    for arg in args[:2]:
        if arg.startswith("-"):
            break
        words.append(arg)
    return " ".join((program, *words))

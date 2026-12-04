"""The ``graftkit`` entry point: find the root, run the core version it pins.

A core pin runs through ``uvx``, an extension through ``uv run``; a delegated run never delegates.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from cli_interview_kit import CliError, Console
from packaging.version import Version

from graftkit import __version__
from graftkit._core.app import build_app
from graftkit._core.context import Context
from graftkit._core.identity import CLI_NAME, CONFIG_FILE, env_var
from graftkit._core.process import UV_INSTALL
from graftkit._core.root import ROOT_ENV, Repo, locate

DELEGATED_ENV = env_var("DELEGATED")
_USAGE_ERROR = 2  # argparse's exit code, e.g. for a command or option it does not know

Runner = Callable[[Sequence[str], Mapping[str, str]], int]


def main(argv: Sequence[str] | None = None, runner: Runner | None = None) -> int:
    """Run ``graftkit``."""
    console = Console()
    args = list(sys.argv[1:] if argv is None else argv)
    try:
        explicit, args = _pop_root(args)
        root = locate(Path.cwd(), explicit)
        if root is not None and not os.environ.get(DELEGATED_ENV):
            delegated = _delegation(root, args)
            if delegated is not None:
                command, repo = delegated
                env = {**os.environ, DELEGATED_ENV: "1", ROOT_ENV: str(root)}
                code = (runner or run_delegated)(command, env)
                hint = _older_pin_hint(repo) if code == _USAGE_ERROR else None
                if hint is not None:
                    console.info(hint)
                return code
    except CliError as error:
        console.error(str(error))
        return 1
    return run_here(Context.load(root), args)


def run_here(context: Context, args: Sequence[str]) -> int:
    """Run a command in this process, warning first about anything the context did not load."""
    for problem in context.problems:
        Console().warning(f"{problem} Only core commands are available; see `{CLI_NAME} doctor`.")
    return build_app(context).main(list(args))


def _pop_root(args: list[str]) -> tuple[Path | None, list[str]]:
    """Take a leading ``--root PATH`` or ``--root=PATH`` off the arguments."""
    if args and args[0].startswith("--root="):
        return Path(args[0].removeprefix("--root=")), args[1:]
    if args and args[0] == "--root":
        if len(args) < 2:
            raise CliError("--root needs a path.")
        return Path(args[1]), args[2:]
    return None, args


# A root whose configuration does not load runs here, so ``doctor`` can report it.
def _delegation(root: Path, args: Sequence[str]) -> tuple[list[str], Repo] | None:
    """Return the command that runs the root's pinned core and the root, or None to run here."""
    try:
        repo = Repo.load(root)
    except CliError:
        return None
    command = _pinned_command(repo)
    if command is None:
        return None
    # The path found is the one run: on Windows a bare name would not find a ``.cmd`` shim.
    program = shutil.which(command[0])
    if program is None:
        raise CliError(
            f"{root} pins its graftkit version, which runs through `{command[0]}`. {UV_INSTALL}"
        )
    return [program, *command[1:], *args], repo


def _older_pin_hint(repo: Repo) -> str | None:
    """Return how to move a core pin older than this version, which may lack a newer command."""
    core = repo.config.cli.core
    if core is None or Version(core) >= Version(__version__):
        return None
    return (
        f"{repo.root} pins graftkit {core}, older than the {__version__} installed here. If the "
        f'command or option is newer, move the pin: [cli] core = "{__version__}" in {CONFIG_FILE}.'
    )


# A root with neither runs here, where the context reports the missing pin.
def _pinned_command(repo: Repo) -> list[str] | None:
    """Return the launch command for a root's pin, or None when this process satisfies it."""
    if repo.extension is not None:
        if _in_environment(repo.root):
            return None
        return ["uv", "run", "--project", str(repo.root), "--frozen", CLI_NAME]
    core = repo.config.cli.core
    if core is None or core == __version__:
        return None
    return ["uvx", "--from", f"{CLI_NAME}=={core}", CLI_NAME]


# uv resolves a relative UV_PROJECT_ENVIRONMENT against the project root.
def _in_environment(root: Path) -> bool:
    """Whether this process runs in the root's own virtual environment."""
    environment = root / os.environ.get("UV_PROJECT_ENVIRONMENT", ".venv")
    return Path(sys.prefix).resolve() == environment.resolve()


def run_delegated(command: Sequence[str], env: Mapping[str, str]) -> int:
    """Run the delegated command in the foreground and return its exit code."""
    try:
        return subprocess.run(list(command), env=dict(env), check=False).returncode  # noqa: S603
    except KeyboardInterrupt:
        return 130

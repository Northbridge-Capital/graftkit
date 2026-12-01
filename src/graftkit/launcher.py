"""The ``graftkit`` entry point: find the root, run the core version it pins.

A repository with an extension pins the core as a dependency, so its commands run inside
its own environment through ``uv run``. A repository without one pins an exact core version,
run from PyPI through ``uvx``. When this process already is the pinned core, or was started by the
launcher (``GRAFTKIT_DELEGATED``), it runs the command itself; it never delegates twice.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from cli_interview_kit import CliError, Console

from graftkit import __version__
from graftkit.app import build_app
from graftkit.config import CliConfig, load_config
from graftkit.context import Context
from graftkit.identity import CLI_NAME, env_var
from graftkit.root import ROOT_ENV, locate

DELEGATED_ENV = env_var("DELEGATED")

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
                env = {**os.environ, DELEGATED_ENV: "1", ROOT_ENV: str(root)}
                return (runner or run_delegated)(delegated, env)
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
def _delegation(root: Path, args: Sequence[str]) -> list[str] | None:
    """Return the command that runs the root's pinned core, or None to run here."""
    try:
        config = load_config(root)
    except CliError:
        return None
    command = _pinned_command(config.cli, root)
    if command is None:
        return None
    if shutil.which(command[0]) is None:
        raise CliError(
            f"{root} pins its graftkit version, which runs through `{command[0]}`; "
            "install uv from https://docs.astral.sh/uv/."
        )
    return [*command, *args]


def _pinned_command(cli: CliConfig, root: Path) -> list[str] | None:
    """Return the launch command for a root's pin, or None when this process satisfies it."""
    if cli.extension is not None:
        if _in_environment(root):
            return None
        return ["uv", "run", "--project", str(root), "--frozen", CLI_NAME]
    if cli.core == __version__:
        return None
    return ["uvx", "--from", f"{CLI_NAME}=={cli.core}", CLI_NAME]


# That is ``.venv`` under the root, or wherever ``UV_PROJECT_ENVIRONMENT`` puts it (relative paths
# are relative to the root, as uv reads them).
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

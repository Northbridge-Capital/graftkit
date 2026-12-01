"""``doctor``: check the machine and the root the CLI runs in.

Declarations and rendering only; ``workflows.doctor`` does the work.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable

from cli_interview_kit import CliError, Command, Invocation
from rich.table import Table

from graftkit.agent import RUN
from graftkit.context import Context
from graftkit.workflows.doctor import GithubCheck, run_checks


def command(
    context: Context,
    which: Callable[[str], str | None] = shutil.which,
    github: GithubCheck | None = None,
) -> Command:
    """Return the ``doctor`` command."""

    def run(invocation: Invocation) -> None:
        checks = run_checks(context, which, github)
        table = Table("Check", "Result", "Detail")
        for check in checks:
            result = "[green]ok[/]" if check.ok else "[red]failed[/]"
            table.add_row(check.name, result, check.detail)
        invocation.console.print(table)
        if failed := [check.name for check in checks if not check.ok]:
            raise CliError(f"doctor found problems: {', '.join(failed)}.")

    return Command(
        name="doctor",
        help="Check the tools this CLI needs and this root.",
        annotations=RUN,
        run=run,
    )

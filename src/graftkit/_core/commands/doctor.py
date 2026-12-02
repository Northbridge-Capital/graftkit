"""``doctor``: check the machine and the root the CLI runs in.

Declarations and rendering only; ``workflows.doctor`` does the work.
"""

from __future__ import annotations

from cli_interview_kit import CliError, Command, Example, Invocation
from rich.table import Table

from graftkit._core.agent import RUN
from graftkit._core.context import Context
from graftkit._core.workflows.doctor import Result, run_checks

_STYLES: dict[Result, str] = {
    "ok": "[green]ok[/]",
    "warning": "[yellow]warning[/]",
    "failed": "[red]failed[/]",
}


def command(context: Context) -> Command:
    """Return the ``doctor`` command."""

    def run(invocation: Invocation) -> None:
        """Run every check and fail if any failed."""
        checks = run_checks(context)
        table = Table("Check", "Result", "Detail")
        for check in checks:
            table.add_row(check.name, _STYLES[check.result], check.detail)
        invocation.console.print(table)
        if failed := [check.name for check in checks if check.result == "failed"]:
            raise CliError(f"doctor found problems: {', '.join(failed)}.")

    return Command(
        name="doctor",
        help="Check the tools this CLI needs and this root.",
        examples=(Example(argv=(), says="Check uv, git, gh, the settings and this root."),),
        annotations=RUN,
        run=run,
    )

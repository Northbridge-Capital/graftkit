"""``describe``: every command available in this root, for people and for agents.

Declarations and rendering only; ``workflows.describe`` does the work.
"""

from __future__ import annotations

from cli_interview_kit import Command, Example, Invocation
from rich.table import Table

from graftkit._core.agent import RUN
from graftkit._core.commands._shared import json_option, print_json
from graftkit._core.context import Context
from graftkit._core.workflows.describe import Catalog, describe


def command(context: Context, catalog: Catalog) -> Command:
    """Return the ``describe`` command."""

    def run(invocation: Invocation) -> None:
        """Print the commands as a table, or as JSON with ``--json``."""
        document = describe(context, catalog())
        if invocation.options["json"]:
            print_json(document.model_dump(mode="json"))
            return
        table = Table("Command", "From", "Help")
        for entry in document.commands:
            table.add_row(entry.command, entry.origin, entry.help)
        invocation.console.print(table)

    return Command(
        name="describe",
        annotations=RUN,
        help="List every command available in this root.",
        examples=(
            Example(argv=("--json",), says="Print every command, with what --describe prints."),
        ),
        options=(json_option("every command, with its options, examples and questions,"),),
        run=run,
    )

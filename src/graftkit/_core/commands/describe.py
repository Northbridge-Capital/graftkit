"""``describe``: every command available in this root, for people and for agents.

Declarations and rendering only; ``workflows.describe`` does the work.
"""

from __future__ import annotations

import json
import sys

from cli_interview_kit import Command, Invocation, Option
from rich.table import Table

from graftkit._core.agent import RUN
from graftkit._core.context import Context
from graftkit._core.workflows.describe import Catalog, describe


def command(context: Context, catalog: Catalog) -> Command:
    """Return the ``describe`` command."""

    def run(invocation: Invocation) -> None:
        """Print the commands as a table, or as JSON with ``--json``."""
        document = describe(context, catalog())
        if invocation.options["json"]:
            _ = sys.stdout.write(json.dumps(document.model_dump(mode="json"), indent=2) + "\n")
            return
        table = Table("Command", "From", "Help")
        for entry in document.commands:
            table.add_row(entry.command, entry.origin, entry.help)
        invocation.console.print(table)

    return Command(
        name="describe",
        annotations=RUN,
        help="List every command available in this root.",
        options=(
            Option(
                dest="json",
                kind="switch",
                help="Print a JSON document with each command's options and questions.",
            ),
        ),
        run=run,
    )

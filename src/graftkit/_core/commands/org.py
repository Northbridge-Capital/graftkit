"""``org``: work across the repositories of the person's GitHub organisation.

Declarations and rendering only; ``workflows.org`` does the work.
"""

from __future__ import annotations

import json
import sys

from cli_interview_kit import Command, Invocation, Option
from rich.table import Table

from graftkit._core.agent import RUN
from graftkit._core.context import Context
from graftkit._core.workflows.org import repositories


def command(context: Context) -> Command:
    """Return the ``org`` command group."""

    def repos(invocation: Invocation) -> None:
        """List the repositories as a table, or as JSON with ``--json``."""
        found = repositories(context.settings, context.github)
        if invocation.options["json"]:
            document = [repository.model_dump(mode="json") for repository in found]
            _ = sys.stdout.write(json.dumps(document, indent=2) + "\n")
            return
        table = Table("Repository", "Access", "Archived", "Description")
        for repository in found:
            table.add_row(
                repository.name,
                repository.permission or "",
                "yes" if repository.archived else "",
                repository.description,
            )
        invocation.console.print(table)

    return Command(
        name="org",
        help="Work across your GitHub organisation's repositories.",
        subcommands=(
            Command(
                name="repos",
                annotations=RUN,
                help="List the organisation's repositories you can see, and your access.",
                options=(
                    Option(
                        dest="json",
                        kind="switch",
                        help="Print the repositories as JSON.",
                    ),
                ),
                run=repos,
            ),
        ),
    )

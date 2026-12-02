"""``org``: work across the repositories of the person's GitHub organisation.

Declarations and rendering only; ``workflows.org`` does the work.
"""

from __future__ import annotations

import json
import sys

from cli_interview_kit import Command, Invocation, Option
from rich.table import Table
from rich.text import Text

from graftkit._core.agent import RUN
from graftkit._core.context import Context
from graftkit._core.github import Repository
from graftkit._core.workflows.org import org_map, repositories


def command(context: Context) -> Command:
    """Return the ``org`` command group."""

    def repos(invocation: Invocation) -> None:
        """List the repositories as a table, or as JSON with ``--json``."""
        found = repositories(context.settings, context.github)
        if invocation.options["json"]:
            fields = set(Repository.model_fields)
            document = [repository.model_dump(mode="json", include=fields) for repository in found]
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

    def show_map(invocation: Invocation) -> None:
        """Print each repository's entry, or the whole map as JSON with ``--json``."""
        found = org_map(context.settings, context.github)
        if invocation.options["json"]:
            _ = sys.stdout.write(found.model_dump_json(indent=2) + "\n")
            return
        for entry in found.repositories:
            heading = Text(entry.name, style="bold")
            heading.append(f"  {entry.permission or ''}  {entry.description}".rstrip())
            invocation.console.print(heading)
            if entry.for_agents:
                invocation.console.print(Text(entry.for_agents))
            if entry.commands:
                listed = ", ".join(command.command for command in entry.commands)
                invocation.console.print(Text(f"Commands: {listed}"))
            invocation.console.print("")

    return Command(
        name="org",
        help="Work across your GitHub organisation's repositories.",
        subcommands=(
            Command(
                name="repos",
                annotations=RUN,
                help="List the organisation's repositories you can see, and your access.",
                options=(_json("the repositories"),),
                run=repos,
            ),
            Command(
                name="map",
                annotations=RUN,
                help="Show what each repository offers others, and its commands.",
                options=(_json("the map"),),
                run=show_map,
            ),
        ),
    )


def _json(what: str) -> Option:
    """Return the ``--json`` switch that prints a result for agents."""
    return Option(dest="json", kind="switch", help=f"Print {what} as JSON.")

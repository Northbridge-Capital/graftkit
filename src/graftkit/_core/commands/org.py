"""``org``: work across the repositories of the person's GitHub organisation.

Declarations and rendering only; ``workflows.org`` does the work.
"""

from __future__ import annotations

import json
import re
import sys
from argparse import ArgumentTypeError
from pathlib import Path

from cli_interview_kit import Command, Invocation, Option
from rich.table import Table
from rich.text import Text

from graftkit._core.agent import RUN
from graftkit._core.context import Context
from graftkit._core.github import Repository
from graftkit._core.identity import CLI_NAME
from graftkit._core.patterns import REPOSITORY_NAME
from graftkit._core.workflows.org import (
    SEARCH_LIMIT,
    clone,
    org_map,
    repositories,
    search,
    sync,
)


def command(context: Context) -> Command:
    """Return the ``org`` command group."""

    def clone_all(invocation: Invocation) -> None:
        """Clone what is missing, then say what was cloned and what was there already."""
        into = Path(invocation.options["into"] or ".")
        with invocation.console.progress("Cloning") as step:
            report = clone(context.settings, context.github, context.git, into, step)
        for name in report.cloned:
            invocation.console.success(f"Cloned {name}")
        if report.present:
            invocation.console.info(f"Already in {into}: {', '.join(report.present)}")

    def sync_all(invocation: Invocation) -> None:
        """Fast-forward the clones, then say what moved and what was left alone, and why."""
        into = Path(invocation.options["into"] or ".")
        with invocation.console.progress("Syncing") as step:
            report = sync(context.settings, context.github, context.git, into, step)
        for name in report.updated:
            invocation.console.success(f"Updated {name}")
        if report.current:
            invocation.console.info(f"Up to date: {', '.join(report.current)}")
        for skipped in report.skipped:
            invocation.console.warning(f"Skipped {skipped.name}: {skipped.reason}")
        if report.missing:
            invocation.console.info(
                f"Not cloned: {', '.join(report.missing)}; `{CLI_NAME} org clone` adds them."
            )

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

    def show_search(invocation: Invocation) -> None:
        """Print each matching file and its passages, or JSON with ``--json``."""
        options = invocation.options
        found = search(
            context.settings, context.github, options["query"], options["repo"], options["limit"]
        )
        if options["json"]:
            document = [match.model_dump(mode="json") for match in found]
            _ = sys.stdout.write(json.dumps(document, indent=2) + "\n")
            return
        if not found:
            invocation.console.info("No file matched.")
        for match in found:
            invocation.console.print(Text(f"{match.repository}/{match.path}", style="bold"))
            for fragment in match.fragments:
                invocation.console.print(Text(fragment))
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
            Command(
                name="search",
                annotations=RUN,
                help="Search the code of the repositories you can read.",
                options=(
                    Option(dest="query", kind="positional", help="What to search for."),
                    Option(
                        dest="repo",
                        metavar="NAME",
                        convert=_repository_name,
                        help="Search only this repository of the organisation.",
                    ),
                    Option(
                        dest="limit",
                        metavar="N",
                        convert=_positive,
                        help=f"The most files to show; default {SEARCH_LIMIT}.",
                    ),
                    _json("the matching files"),
                ),
                run=show_search,
            ),
            Command(
                name="clone",
                annotations=RUN,
                help="Clone every repository you can see that the folder lacks.",
                options=(_INTO,),
                run=clone_all,
            ),
            Command(
                name="sync",
                annotations=RUN,
                help="Fast-forward every clean clone in the folder.",
                options=(_INTO,),
                run=sync_all,
            ),
        ),
    )


_INTO = Option(
    dest="into", metavar="DIR", help="The folder that holds the clones; default the current one."
)


def _json(what: str) -> Option:
    """Return the ``--json`` switch that prints a result for agents."""
    return Option(dest="json", kind="switch", help=f"Print {what} as JSON.")


# argparse prints an ArgumentTypeError's message; for a ValueError it prints the function's name.
def _repository_name(value: str) -> str:
    """Return a repository name given without its organisation, or refuse it."""
    if not re.fullmatch(REPOSITORY_NAME, value):
        raise ArgumentTypeError(
            f"`{value}` is not a repository name; give it without the organisation"
        )
    return value


def _positive(value: str) -> int:
    """Return a whole number above zero, or refuse it."""
    if not value.isdigit() or int(value) < 1:
        raise ArgumentTypeError(f"`{value}` is not a whole number above zero")
    return int(value)

"""The describe workflow: every command available in a root, as one document."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator

from cli_interview_kit import Command
from pydantic import Field

from graftkit._core.agent import AgentPolicy, policy
from graftkit._core.context import Context
from graftkit._core.identity import CLI_NAME
from graftkit._core.models import FrozenModel

DESCRIBE_FORMAT_VERSION = 1

Catalog = Callable[[], tuple[tuple[str, Command], ...]]
"""Returns every top-level command with its origin (``core`` or the extension's name)."""


class CommandEntry(FrozenModel):
    """One runnable command, as agents read it."""

    command: str = Field(description="The full command line, e.g. ``graftkit skills sync``.")
    origin: str = Field(description="``core``, or the name of the extension that adds it.")
    help: str = Field(description="What the command does, in one sentence.")
    agent: AgentPolicy = Field(description="Whether an agent may run it or hands it to the user.")
    options: tuple[dict[str, object], ...] = Field(
        description="Its plain options, as cli-interview-kit describes them."
    )
    interview: dict[str, object] | None = Field(
        description="Its ``--questions`` document, or None when it asks nothing."
    )


class Description(FrozenModel):
    """The describe document: the root, its extension, and every runnable command."""

    version: int = Field(
        default=DESCRIBE_FORMAT_VERSION, description="Raised when a field changes meaning."
    )
    root: str | None = Field(description="The root's path, or None outside any repository.")
    extension: str | None = Field(description="The root's extension, if it has one.")
    problems: tuple[str, ...] = Field(description="Why the config or extension did not load.")
    commands: tuple[CommandEntry, ...] = Field(description="Every runnable command, in order.")


def describe(context: Context, catalog: Iterable[tuple[str, Command]]) -> Description:
    """Return the describe document for a context and its commands."""
    return Description(
        root=str(context.root) if context.root else None,
        extension=context.extension.name if context.extension else None,
        problems=context.problems,
        commands=tuple(
            entry for origin, top in catalog for entry in _entries(top, (CLI_NAME,), origin)
        ),
    )


def _entries(command: Command, path: tuple[str, ...], origin: str) -> Iterator[CommandEntry]:
    """Yield the runnable commands under a command, depth first."""
    path = (*path, command.name)
    line = " ".join(path)
    if command.run is not None:
        options = [option.describe() for option in command.options]
        yield CommandEntry(
            command=line,
            origin=origin,
            help=command.help,
            agent=policy(command),
            options=tuple(options),
            interview=(
                command.interview.document(line, options, command.annotations)
                if command.interactive
                else None
            ),
        )
    for sub in command.subcommands:
        yield from _entries(sub, path, origin)

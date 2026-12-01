"""The describe workflow: every command available in a root, as one document."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from typing import Any

from cli_interview_kit import Command

from graftkit.agent import policy
from graftkit.context import Context
from graftkit.identity import CLI_NAME

DESCRIBE_FORMAT_VERSION = 1

Catalog = Callable[[], tuple[tuple[str, Command], ...]]
"""Returns every top-level command with its origin (``core`` or the extension's name)."""


def describe(context: Context, catalog: Iterable[tuple[str, Command]]) -> dict[str, Any]:
    """Return the describe document: the root, its extension, and each command with its policy."""
    return {
        "version": DESCRIBE_FORMAT_VERSION,
        "root": str(context.root) if context.root else None,
        "extension": context.extension.name if context.extension else None,
        "problems": list(context.problems),
        "commands": [
            entry for origin, top in catalog for entry in _entries(top, (CLI_NAME,), origin)
        ],
    }


def _entries(command: Command, path: tuple[str, ...], origin: str) -> Iterator[dict[str, Any]]:
    """Yield the runnable commands under a command, depth first."""
    path = (*path, command.name)
    line = " ".join(path)
    if command.run is not None:
        options = [option.describe() for option in command.options]
        yield {
            "command": line,
            "origin": origin,
            "help": command.help,
            "agent": policy(command),
            "options": options,
            "interview": command.interview.document(line, options) if command.interactive else None,
        }
    for sub in command.subcommands:
        yield from _entries(sub, path, origin)

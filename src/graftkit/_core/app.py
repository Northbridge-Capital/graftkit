"""Assembling one cli-interview-kit App from the core commands and the root's extension."""

from __future__ import annotations

from cli_interview_kit import App, Command

from graftkit import __version__
from graftkit._core.commands import config, describe, doctor, extension, init, org, skills
from graftkit._core.context import Context
from graftkit._core.identity import CLI_NAME


def build_app(context: Context) -> App:
    """Return the app for a context: the core commands, then the extension's."""
    catalog: list[tuple[str, Command]] = []
    core = (
        config.command(context),
        describe.command(context, lambda: tuple(catalog)),
        doctor.command(context),
        extension.command(context),
        init.command(context),
        org.command(context),
        skills.command(context, lambda: tuple(catalog)),
    )
    origin = context.extension_name if context.extension else "core"
    catalog.extend(("core", command) for command in core)
    catalog.extend((origin, command) for command in context.commands)
    where = f" in {context.root}" if context.root else ""
    return App(
        name=CLI_NAME,
        description=f"Root-aware developer tooling and agent skills{where}.",
        version=__version__,
        commands=tuple(command for _, command in catalog),
    )

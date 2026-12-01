"""Extensions: the commands a repository adds to the shared core.

A repository publishes one ``Extension`` as an entry point of its own package::

    [project.entry-points."graftkit.extensions"]
    acme-tools = "acme_tools.graftkit:EXTENSION"

and names it in ``graftkit.toml`` (``[cli] extension = "acme-tools"``). The standard layout
puts one command per module in a ``commands`` package, which ``Extension.from_package``
collects; ``graftkit extension new`` scaffolds it.
"""

from __future__ import annotations

import importlib
import pkgutil
from collections.abc import Callable
from importlib.metadata import EntryPoint, entry_points
from types import ModuleType
from typing import cast

from cli_interview_kit import CliError, Command
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from graftkit import commands as core_commands
from graftkit.errors import one_line
from graftkit.identity import CLI_NAME
from graftkit.patterns import NAME
from graftkit.root import Repo

ENTRY_POINT_GROUP = f"{CLI_NAME}.extensions"
"""The entry point group an extension is published in."""

# The core follows its own standard, one module per command named after it, so its command names
# are its modules' names; ``help`` is argparse's.
RESERVED = frozenset(
    {info.name for info in pkgutil.iter_modules(core_commands.__path__)} | {"help"}
)
"""Top-level command names that belong to the core in every repository."""

CommandFactory = Callable[[Repo], Command]
"""What every command module of an extension defines as ``command``."""


class Extension(BaseModel):
    """What a repository adds to the core: a name and a factory of its commands.

    The factory receives the ``Repo``, so commands never work out the root themselves.

    Attributes
    ----------
    name
        The extension's name: its entry point and ``[cli] extension``.
    commands
        Returns the repository's top-level commands for a root.
    package
        The commands package when built with ``from_package``, for conformance.

    Methods
    -------
    from_package
        Build an extension from a package with one command per module.
    """

    model_config = ConfigDict(frozen=True)

    name: str = Field(pattern=NAME)
    commands: Callable[[Repo], tuple[Command, ...]]
    package: str | None = None

    @classmethod
    def from_package(cls, name: str, package: str) -> Extension:
        """Return an extension whose commands are the modules of a package.

        Every module in the package defines ``command(repo: Repo) -> Command``; modules whose
        names start with an underscore are helpers and are skipped. Commands appear in module
        name order.

        Parameters
        ----------
        name
            The extension's name, equal to its entry point name.
        package
            The dotted name of the commands package.

        Returns
        -------
        The extension.
        """

        def commands(repo: Repo) -> tuple[Command, ...]:
            return tuple(factory(repo) for _, factory in command_modules(package))

        return cls(name=name, commands=commands, package=package)


def command_modules(package: str) -> list[tuple[str, CommandFactory]]:
    """Return each command module of a package with its ``command`` factory."""
    imported = _import(package)
    found: list[tuple[str, CommandFactory]] = []
    for info in sorted(pkgutil.iter_modules(imported.__path__), key=lambda info: info.name):
        if info.name.startswith("_"):
            continue
        module = _import(f"{package}.{info.name}")
        factory: object = getattr(module, "command", None)
        if not callable(factory):
            raise CliError(f"`{package}.{info.name}` defines no `command(repo)` function.")
        found.append((info.name, cast("CommandFactory", factory)))
    return found


def _import(module: str) -> ModuleType:
    """Import a module of an extension, turning its failure into a ``CliError``."""
    try:
        return importlib.import_module(module)
    except (ImportError, SyntaxError) as error:
        raise CliError(f"Cannot import `{module}`: {error}.") from error


def load_extension(name: str) -> Extension:
    """Load an extension from its entry point in the current environment."""
    found: list[EntryPoint] = list(entry_points(group=ENTRY_POINT_GROUP, name=name))
    if not found:
        installed = sorted(point.name for point in entry_points(group=ENTRY_POINT_GROUP))
        raise CliError(
            f"No extension `{name}` is installed (entry point group `{ENTRY_POINT_GROUP}`; "
            f"installed: {', '.join(installed) or 'none'}). Is the repository installed in "
            "its environment (`uv sync`)?"
        )
    try:
        extension = found[0].load()
    except (ImportError, AttributeError) as error:
        raise CliError(f"Cannot load extension `{name}` ({found[0].value}): {error}.") from error
    if not isinstance(extension, Extension):
        raise CliError(f"Entry point `{name}` ({found[0].value}) is not a graftkit.Extension.")
    if extension.name != name:
        raise CliError(
            f"Entry point `{name}` holds the extension `{extension.name}`; use one name."
        )
    return extension


def extension_commands(extension: Extension, repo: Repo) -> tuple[Command, ...]:
    """Return an extension's commands for a root; refuse invalid, duplicate or reserved ones."""
    try:
        commands = extension.commands(repo)
    except ValidationError as error:
        raise CliError(
            f"Extension `{extension.name}` declares an invalid command: {one_line(error)}."
        ) from error
    names = [command.name for command in commands]
    if duplicated := sorted({name for name in names if names.count(name) > 1}):
        raise CliError(
            f"Extension `{extension.name}` declares commands twice: {', '.join(duplicated)}."
        )
    if clashes := sorted(set(names) & RESERVED):
        raise CliError(
            f"Extension `{extension.name}` uses names the core reserves: {', '.join(clashes)}."
        )
    return commands

"""Extensions: the commands a repository adds to the shared core.

A root's ``pyproject.toml`` declares its ``Extension`` as an entry point in the
``graftkit.extensions`` group; graftkit loads that object inside the root's environment.
"""

from __future__ import annotations

import importlib
import pkgutil
from collections.abc import Callable
from importlib.metadata import EntryPoint
from types import ModuleType

from cli_interview_kit import CliError, Command
from pydantic import Field, ValidationError

from graftkit._core import commands as core_commands
from graftkit._core.errors import one_line
from graftkit._core.models import FrozenModel
from graftkit._core.project import ENTRY_POINT_GROUP, ExtensionEntry
from graftkit._core.root import Repo

# The core follows its own standard (module = command, `_` = helper); `help` is argparse's.
RESERVED = frozenset(
    {info.name for info in pkgutil.iter_modules(core_commands.__path__) if info.name[0] != "_"}
    | {"help"}
)
"""Top-level command names that belong to the core in every repository."""

CommandFactory = Callable[[Repo], Command]
"""What every command module of an extension defines as ``command``."""


class Extension(FrozenModel):
    """What a repository adds to the core: a factory of its commands.

    The factory receives the ``Repo``, so commands never work out the root themselves. The
    extension has no name of its own: graftkit shows the name of the project that declares it.

    Methods
    -------
    from_package
        Build an extension from a package with one command per module.
    """

    commands: Callable[[Repo], tuple[Command, ...]] = Field(
        description="Returns the repository's top-level commands for a root."
    )
    package: str | None = Field(
        default=None,
        description="The commands package when built with ``from_package``, for conformance.",
    )

    @classmethod
    def from_package(cls, package: str) -> Extension:
        """Return an extension whose commands are the modules of a package.

        Every module in the package defines ``command(repo: Repo) -> Command``; modules whose
        names start with an underscore are helpers and are skipped. Commands appear in module
        name order.

        Parameters
        ----------
        package
            The dotted name of the commands package, e.g. ``f"{__name__}.commands"``.

        Returns
        -------
        The extension.
        """

        def commands(repo: Repo) -> tuple[Command, ...]:
            """Build one command per command module, in name order."""
            return tuple(factory(repo) for _, factory in command_modules(package))

        return cls(commands=commands, package=package)


def command_modules(package: str) -> list[tuple[str, CommandFactory]]:
    """Return each command module of a package with its ``command`` factory."""
    imported = _import(package)
    found: list[tuple[str, CommandFactory]] = []
    for info in sorted(pkgutil.iter_modules(imported.__path__), key=lambda info: info.name):
        if info.name.startswith("_"):
            continue
        found.append((info.name, _factory(f"{package}.{info.name}")))
    return found


def _factory(module_name: str) -> CommandFactory:
    """Return a module's ``command(repo)``, checking at run time that it builds a Command."""
    function: object = getattr(_import(module_name), "command", None)
    if not callable(function):
        raise CliError(f"`{module_name}` defines no `command(repo)` function.")

    def factory(repo: Repo) -> Command:
        """Build the module's command for a root."""
        command = function(repo)
        if not isinstance(command, Command):
            raise CliError(
                f"`{module_name}.command` returned {type(command).__name__}, not a Command."
            )
        return command

    return factory


def _import(module: str) -> ModuleType:
    """Import a module of an extension, turning its failure into a ``CliError``."""
    try:
        return importlib.import_module(module)
    except (ImportError, SyntaxError) as error:
        raise CliError(f"Cannot import `{module}`: {error}.") from error


def load_extension(entry: ExtensionEntry) -> Extension:
    """Load the extension a root declares, in the current environment."""
    point = EntryPoint(name=entry.project, value=entry.target, group=ENTRY_POINT_GROUP)
    try:
        extension = point.load()
    except (ImportError, AttributeError) as error:
        raise CliError(
            f"Cannot load the extension `{entry.target}` that `{entry.project}` declares: "
            f"{error}. Is the repository installed in its environment (`uv sync`)?"
        ) from error
    if not isinstance(extension, Extension):
        raise CliError(f"`{entry.target}` is not a graftkit.Extension.")
    return extension


def extension_commands(extension: Extension, repo: Repo) -> tuple[Command, ...]:
    """Return an extension's commands for a root; refuse invalid, duplicate or reserved ones."""
    try:
        commands = extension.commands(repo)
    except ValidationError as error:
        raise CliError(f"The extension declares an invalid command: {one_line(error)}.") from error
    names = [command.name for command in commands]
    if duplicated := sorted({name for name in names if names.count(name) > 1}):
        raise CliError(f"The extension declares commands twice: {', '.join(duplicated)}.")
    if clashes := sorted(set(names) & RESERVED):
        raise CliError(f"The extension uses names the core reserves: {', '.join(clashes)}.")
    return commands

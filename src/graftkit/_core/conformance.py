"""The standard every command follows, core and extensions alike, checked mechanically.

The rules are in ``docs/extending.md``; ``doctor`` and ``assert_conformant`` report violations.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator

from cli_interview_kit import CliError, Command

from graftkit._core.agent import annotation_problems, policy
from graftkit._core.extension import Extension, command_modules, extension_commands
from graftkit._core.patterns import NAME
from graftkit._core.root import Repo

HELP_MAX = 80
_NAME = re.compile(NAME)


def check_commands(commands: Iterable[Command]) -> list[str]:
    """Return every rule a set of top-level commands, and everything under them, breaks."""
    return [problem for command in commands for problem in _check(command, (command.name,))]


def check_extension(extension: Extension, repo: Repo) -> list[str]:
    """Return every rule an extension breaks."""
    try:
        commands = extension_commands(extension, repo)
    except CliError as error:
        return [str(error)]
    problems = check_commands(commands)
    if not commands:
        problems.append(f"extension `{extension.name}` has no commands")
    if extension.package is not None:
        for (module, _), command in zip(command_modules(extension.package), commands, strict=True):
            expected = module.replace("_", "-")
            if command.name != expected:
                problems.append(
                    f"{extension.package}.{module} defines `{command.name}`; name it `{expected}`"
                )
    return problems


def _check(command: Command, path: tuple[str, ...]) -> Iterator[str]:
    """Yield the violations of one command and everything under it."""
    where = " ".join(path)
    if not _NAME.fullmatch(command.name):
        yield f"`{where}`: name must be lowercase words joined by hyphens"
    yield from _help(f"`{where}`", command.help)
    for problem in annotation_problems(command):
        yield f"`{where}`: {problem}"
    # An agent runs these itself, so each shows it a command line that works.
    if command.run is not None and policy(command) == "run" and not command.examples:
        yield f"`{where}`: an agent may run it, so it needs at least one example"
    for option in command.options:
        yield from _help(f"`{where}` option `{option.dest}`", option.help)
    for question in command.interview.questions:
        yield from _help(f"`{where}` question `{question.key}`", question.help)
    for sub in command.subcommands:
        yield from _check(sub, (*path, sub.name))


def _help(where: str, text: str) -> Iterator[str]:
    """Yield the violations of one help text."""
    if not (text[:1].isupper() or text.startswith("`")):
        yield f"{where}: help must start with a capital letter or a backtick"
    if not text.endswith("."):
        yield f"{where}: help must end with a period"
    if len(text) > HELP_MAX:
        yield f"{where}: help has {len(text)} characters; the limit is {HELP_MAX}"

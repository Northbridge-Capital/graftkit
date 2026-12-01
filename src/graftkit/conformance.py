"""The standard every command follows, core and extensions alike, checked mechanically.

Rules:

* Names are lowercase words joined by single hyphens; top-level names avoid the core's.
* Help texts (commands, options, questions) are one sentence: they start with a capital
  letter or a backtick, end with a period, and fit in 80 characters.
* ``graftkit.*`` annotations are known ones with valid values (see ``graftkit.agent``).
* In an extension built with ``Extension.from_package``, each module defines exactly one
  top-level command named after it (``deploy_bundle.py`` -> ``deploy-bundle``).

``graftkit doctor`` reports violations, and every extension's test suite runs
``assert_conformant`` (``graftkit.testing``), so the standard holds as code changes.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator

from cli_interview_kit import CliError, Command

from graftkit.agent import annotation_problems
from graftkit.extension import Extension, command_modules, reserved_clashes
from graftkit.patterns import NAME
from graftkit.root import Repo

HELP_MAX = 80
_NAME = re.compile(NAME)


def check_commands(commands: Iterable[Command], *, top_level_reserved: bool = True) -> list[str]:
    """Return every rule a set of top-level commands breaks."""
    problems: list[str] = []
    commands = list(commands)
    names = [command.name for command in commands]
    if duplicated := sorted({name for name in names if names.count(name) > 1}):
        problems.append(f"duplicate top-level commands: {', '.join(duplicated)}")
    if top_level_reserved and (clashes := reserved_clashes(names)):
        problems.append(f"reserved top-level names: {', '.join(clashes)}")
    for command in commands:
        problems.extend(_check(command, (command.name,)))
    return problems


def check_extension(extension: Extension, repo: Repo) -> list[str]:
    """Return every rule an extension breaks."""
    try:
        commands = extension.commands(repo)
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

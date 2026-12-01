"""``init``: onboard a repository.

Declarations and rendering only; ``workflows.init`` does the work.
"""

from __future__ import annotations

import re
from pathlib import Path

from cli_interview_kit import CliError, Command, Interview, Invocation, Question

from graftkit.agent import RUN
from graftkit.context import Context
from graftkit.identity import CLI_NAME
from graftkit.patterns import REPOSITORY
from graftkit.skills.harness import HARNESSES
from graftkit.workflows.init import init


def command(context: Context) -> Command:
    """Return the ``init`` command."""
    settings = context.settings
    return Command(
        name="init",
        annotations=RUN,
        help="Make the current folder a root: graftkit.toml, settings and a CI check.",
        interview=Interview(
            questions=(
                Question(
                    key="harnesses",
                    section="skills",
                    kind="multiselect",
                    prompt="Harnesses",
                    help="The coding-agent harnesses this repository's skills serve.",
                    choices=tuple(HARNESSES),
                ),
                Question(
                    key="content_repository",
                    section="settings",
                    kind="text",
                    prompt="Content repository",
                    help="Shared skills, bundles and allow-list, `owner/name`; blank for none.",
                    default=settings.content_repository or "",
                    validator=_optional_repository,
                ),
                Question(
                    key="workflow",
                    section="ci",
                    kind="confirm",
                    prompt="Add the CI check workflow?",
                    help="Write the CI check that runs `skills sync --check` on every change.",
                    default=True,
                ),
            )
        ),
        run=lambda i: _init(context, i),
    )


def _repository(value: str) -> str:
    """Validate an ``owner/name`` repository."""
    repository = value.strip()
    if not re.fullmatch(REPOSITORY, repository):
        raise ValueError("Use `owner/name`.")
    return repository


def _optional_repository(value: str) -> str:
    """Validate a repository, allowing blank for none."""
    return _repository(value) if value.strip() else ""


def _init(context: Context, invocation: Invocation) -> None:
    """Make the current folder a root."""
    if context.root is not None:
        raise CliError(f"{context.root} is already a root.")
    answers = invocation.answers
    written = init(
        Path.cwd(),
        list(answers["harnesses"]),
        answers["content_repository"] or None,
        workflow=bool(answers["workflow"]),
    )
    console = invocation.console
    for path in written:
        console.info(f"created {path}")
    console.success(f"Next: `{CLI_NAME} skills add …` or `{CLI_NAME} skills new`.")

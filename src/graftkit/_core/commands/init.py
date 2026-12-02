"""``init``: onboard a repository.

Declarations and rendering only; ``workflows.init`` does the work.
"""

from __future__ import annotations

from pathlib import Path

from cli_interview_kit import CliError, Command, Example, Interview, Invocation, Question

from graftkit._core.agent import RUN
from graftkit._core.commands._shared import setting_question
from graftkit._core.context import Context
from graftkit._core.identity import CLI_NAME, CONFIG_FILE
from graftkit._core.skills.harness import HARNESSES
from graftkit._core.workflows.init import init


def command(context: Context) -> Command:
    """Return the ``init`` command."""
    return Command(
        name="init",
        annotations=RUN,
        help=f"Make the current folder a root: {CONFIG_FILE}, settings and a CI check.",
        examples=(
            Example(
                argv=("--yes", "--harnesses", "claude", "--harnesses", "codex"),
                says="Make a root that serves Claude Code and Codex, with the CI check.",
            ),
        ),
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
                setting_question("content_repository"),
                Question(
                    key="workflow",
                    section="ci",
                    kind="confirm",
                    prompt="Add the CI check workflow?",
                    help="Write the CI check that runs `skills sync --check` on every change.",
                    default=True,
                ),
            ),
            defaults={
                "content_repository": lambda answers, item: (
                    context.settings.content_repository or ""
                )
            },
        ),
        run=lambda i: _init(context, i),
    )


def _init(context: Context, invocation: Invocation) -> None:
    """Make the current folder a root."""
    # One root per repository: nested roots are not supported.
    if context.root is not None:
        raise CliError(f"This folder is inside the root {context.root}; it cannot hold another.")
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

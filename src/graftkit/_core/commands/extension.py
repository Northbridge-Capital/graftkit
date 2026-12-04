"""``extension``: scaffold a repository's extension in the standard shape, and check it.

Declarations and rendering only; ``workflows.extension`` does the work.
"""

from __future__ import annotations

from cli_interview_kit import CliError, Command, Example, Interview, Invocation, Question

from graftkit._core.agent import RUN
from graftkit._core.conformance import check_extension
from graftkit._core.context import Context
from graftkit._core.identity import CLI_NAME, CONFIG_FILE
from graftkit._core.project import ENTRY_POINT_GROUP, PROJECT_FILE
from graftkit._core.workflows.extension import PACKAGE, default_package, scaffold


def command(context: Context) -> Command:
    """Return the ``extension`` command group."""
    return Command(
        name="extension",
        help="Scaffold this repository's extension in the standard shape, or check it.",
        subcommands=(
            Command(
                name="new",
                annotations=RUN,
                help="Scaffold an extension with one example command and its tests.",
                examples=(
                    Example(
                        argv=("--yes", "--package", "billing_tools"),
                        says="Scaffold the extension in the package billing_tools.",
                    ),
                ),
                interview=Interview(
                    questions=(
                        Question(
                            key="package",
                            section="extension",
                            kind="text",
                            prompt="Package",
                            help="The importable package the extension goes in.",
                            default=default_package(context.root),
                            validator=_valid_package,
                        ),
                    )
                ),
                run=lambda i: _new(context, i),
            ),
            Command(
                name="check",
                annotations=RUN,
                help="Check this root's extension against the command standard.",
                examples=(Example(argv=(), says="Check every command of this root's extension."),),
                run=lambda i: _check(context, i),
            ),
        ),
    )


def _valid_package(value: str) -> str:
    """Validate a dotted package name."""
    package = value.strip()
    if not PACKAGE.fullmatch(package):
        raise ValueError("Use a dotted Python package name, e.g. `mypackage`.")
    return package


def _new(context: Context, invocation: Invocation) -> None:
    """Scaffold an extension in the current root."""
    if context.root is None:
        raise CliError(f"Run this inside a repository with a {CONFIG_FILE}.")
    written = scaffold(context.root, invocation.answers["package"])
    console = invocation.console
    for path in written:
        console.info(f"created {path}")
    console.info(
        f"declared the extension in {PROJECT_FILE} and removed any core pin from {CONFIG_FILE}"
    )
    console.success(
        f"Next: `uv sync`, then `{CLI_NAME} hello` and `uv run pytest tests/{CLI_NAME}`."
    )


def _check(context: Context, invocation: Invocation) -> None:
    """Check the root's extension against the command standard."""
    if context.repo is None or context.extension is None:
        detail = " ".join(context.problems) or (
            f'{PROJECT_FILE} declares none in [project.entry-points."{ENTRY_POINT_GROUP}"].'
        )
        raise CliError(f"No extension to check: {detail}")
    problems = check_extension(context.extension, context.repo)
    for problem in problems:
        invocation.console.error(problem)
    if problems:
        raise CliError(f"{len(problems)} conformance problem(s).")
    invocation.console.success(f"Extension `{context.extension_name}` follows the standard.")

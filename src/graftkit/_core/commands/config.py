"""``config``: ask for every setting and write them to one layer; show or remove them.

Declarations and rendering only; ``workflows.settings`` does the work.
"""

from __future__ import annotations

from cli_interview_kit import (
    Command,
    DefaultSource,
    Example,
    Interview,
    Invocation,
    Option,
    Question,
)
from rich.table import Table

from graftkit._core.agent import RUN
from graftkit._core.commands._shared import json_option, print_json, setting_question
from graftkit._core.context import Context
from graftkit._core.identity import CONFIG_FILE
from graftkit._core.settings import FileLayer, Settings, layer_location
from graftkit._core.workflows.settings import current, show, unset, write

_IN_ROOT = "in_root"
"""The question, and switch, that writes the root's ``[settings]`` instead of the user config."""


def command(context: Context) -> Command:
    """Return the ``config`` command group."""

    def value_in_layer(name: str) -> DefaultSource:
        """Return a default source: the setting's value in the layer being written."""
        return lambda answers, item: current(context.root, _layer(answers.get(_IN_ROOT))).get(name)

    def ask(invocation: Invocation) -> None:
        """Write the answers, then say what changed and what a later layer overrides."""
        answers = invocation.answers
        values = {name: value for name in Settings.model_fields if (value := answers.get(name))}
        report = write(context.root, values, _layer(answers[_IN_ROOT]))
        if not report.written:
            invocation.console.info("Nothing changed.")
            return
        invocation.console.success(f"Set {', '.join(report.written)} in {report.path}")
        for name, layer in report.overridden.items():
            invocation.console.warning(
                f"{name} is still overridden by {layer_location(layer, name)}."
            )

    def show_all(invocation: Invocation) -> None:
        """Print each setting, its value and its layer, or JSON with ``--json``."""
        found = show(context.root)
        if invocation.options["json"]:
            print_json([setting.model_dump(mode="json") for setting in found])
            return
        table = Table("Setting", "Value", "From")
        for setting in found:
            table.add_row(setting.name, setting.value or "", setting.layer)
        invocation.console.print(table)

    def remove(invocation: Invocation) -> None:
        """Remove a setting from the user config, or from the root with ``--in-root``."""
        name = invocation.options["name"]
        path = unset(context.root, name, _layer(invocation.options[_IN_ROOT]))
        if path is None:
            invocation.console.info(f"{name} is not set there; nothing changed.")
        else:
            invocation.console.success(f"Removed {name} from {path}")

    inside = context.root is not None
    return Command(
        name="config",
        annotations=RUN,
        help="Ask for every setting; write your user config, or this root's with --in-root.",
        examples=(
            Example(
                argv=("--yes", "--organisation", "acme"),
                says="Set your organisation in your user config; keep the other settings.",
            ),
        ),
        interview=Interview(
            questions=(
                Question(
                    key=_IN_ROOT,
                    section="where",
                    kind="confirm",
                    prompt=f"Write this root's {CONFIG_FILE} instead of your user config?",
                    help=f"Write the root's [settings] in {CONFIG_FILE}, not your user config.",
                    default=False,
                    prompted=inside,
                ),
                *(setting_question(name) for name in Settings.model_fields),
            ),
            defaults={name: value_in_layer(name) for name in Settings.model_fields},
        ),
        run=ask,
        subcommands=(
            Command(
                name="show",
                annotations=RUN,
                help="Show every setting, its value, and the layer it comes from.",
                examples=(
                    Example(argv=("--json",), says="Print every setting and its layer as JSON."),
                ),
                options=(json_option("the settings"),),
                run=show_all,
            ),
            Command(
                name="unset",
                annotations=RUN,
                help="Remove a setting from your user config, or this root's with --in-root.",
                examples=(
                    Example(argv=("git_email",), says="Remove git_email from your user config."),
                    Example(
                        argv=("content_repository", "--in-root"),
                        says="Remove content_repository from this root's [settings].",
                    ),
                ),
                options=(
                    Option(
                        dest="name",
                        kind="positional",
                        choices=tuple(Settings.model_fields),
                        help="The setting.",
                    ),
                    Option(
                        dest=_IN_ROOT,
                        kind="switch",
                        help=f"Remove it from the root's [settings] in {CONFIG_FILE}.",
                    ),
                ),
                run=remove,
            ),
        ),
    )


def _layer(in_root: object) -> FileLayer:
    """Return the layer the ``in_root`` answer or switch chooses."""
    return "root" if in_root else "user"

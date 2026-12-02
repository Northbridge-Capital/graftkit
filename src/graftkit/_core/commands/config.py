"""``config``: ask for every setting and write them to one layer; show or remove them.

Declarations and rendering only; ``workflows.settings`` does the work.
"""

from __future__ import annotations

import json
import sys

from cli_interview_kit import (
    Command,
    DefaultSource,
    Interview,
    Invocation,
    Option,
    Question,
    Validator,
)
from pydantic import ValidationError
from rich.table import Table

from graftkit._core.agent import RUN
from graftkit._core.context import Context
from graftkit._core.errors import one_line
from graftkit._core.identity import CONFIG_FILE, env_var
from graftkit._core.settings import Settings
from graftkit._core.workflows.settings import layer_values, show, unset, write

_ROOT = "root"
"""The question, and flag, that writes to the root's ``[settings]`` instead of the user config."""


def setting_question(name: str, default: str | None = None) -> Question:
    """Return the question that asks for a setting, from its field: help and validation."""
    return Question(
        key=name,
        section="settings",
        kind="text",
        prompt=name.replace("_", " ").capitalize(),
        help=(Settings.model_fields[name].description or "").replace("``", "`"),
        default=default,
        default_from=None if default is not None else name,
        validator=_validator(name),
    )


def command(context: Context) -> Command:
    """Return the ``config`` command group."""

    def current(name: str) -> DefaultSource:
        """Return a default source: the setting's value in the layer being written."""
        return lambda answers, item: layer_values(
            context.root, into_root=bool(answers.get(_ROOT))
        ).get(name)

    def ask(invocation: Invocation) -> None:
        """Write the answers, then say what changed and what a later layer overrides."""
        answers = invocation.answers
        values = {name: value for name in Settings.model_fields if (value := answers.get(name))}
        report = write(context.root, values, into_root=bool(answers[_ROOT]))
        if not report.written:
            invocation.console.info("Nothing changed.")
            return
        invocation.console.success(f"Set {', '.join(report.written)} in {report.path}")
        for name, layer in report.overridden.items():
            where = env_var(name) if layer == "environment" else f"[settings] in {CONFIG_FILE}"
            invocation.console.warning(f"{name} is still overridden by {where}.")

    def show_all(invocation: Invocation) -> None:
        """Print each setting, its value and its layer, or JSON with ``--json``."""
        found = show(context.root)
        if invocation.options["json"]:
            document = [setting.model_dump(mode="json") for setting in found]
            _ = sys.stdout.write(json.dumps(document, indent=2) + "\n")
            return
        table = Table("Setting", "Value", "From")
        for setting in found:
            table.add_row(setting.name, setting.value or "", setting.layer)
        invocation.console.print(table)

    def remove(invocation: Invocation) -> None:
        """Remove a setting from the user config, or from the root with ``--root``."""
        name = invocation.options["name"]
        path = unset(context.root, name, into_root=invocation.options[_ROOT])
        if path is None:
            invocation.console.info(f"{name} is not set there; nothing changed.")
        else:
            invocation.console.success(f"Removed {name} from {path}")

    in_root = context.root is not None
    return Command(
        name="config",
        annotations=RUN,
        help="Ask for every setting; write your user config, or this root's with --root.",
        interview=Interview(
            questions=(
                Question(
                    key=_ROOT,
                    section="where",
                    kind="confirm",
                    prompt=f"Write this root's {CONFIG_FILE} instead of your user config?",
                    help=f"Write the root's [settings] in {CONFIG_FILE}, not your user config.",
                    default=False,
                    prompted=in_root,
                ),
                *(setting_question(name) for name in Settings.model_fields),
            ),
            defaults={name: current(name) for name in Settings.model_fields},
        ),
        run=ask,
        subcommands=(
            Command(
                name="show",
                annotations=RUN,
                help="Show every setting, its value, and the layer it comes from.",
                options=(Option(dest="json", kind="switch", help="Print the settings as JSON."),),
                run=show_all,
            ),
            Command(
                name="unset",
                annotations=RUN,
                help="Remove a setting from your user config, or this root's with --root.",
                options=(
                    Option(
                        dest="name",
                        kind="positional",
                        choices=tuple(Settings.model_fields),
                        help="The setting.",
                    ),
                    Option(
                        dest=_ROOT,
                        kind="switch",
                        help=f"Remove it from the root's [settings] in {CONFIG_FILE}.",
                    ),
                ),
                run=remove,
            ),
        ),
    )


def _validator(name: str) -> Validator:
    """Return a validator that checks an answer against the setting's field; blank is allowed."""

    def valid_setting(value: str) -> str:
        """Return the answer, stripped, or raise with what is wrong with it."""
        answer = value.strip()
        if answer:
            try:
                _ = Settings.model_validate({name: answer})
            except ValidationError as error:
                raise ValueError(one_line(error)) from error
        return answer

    return valid_setting

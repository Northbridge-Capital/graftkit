"""What several commands declare alike: the ``--json`` switch, its output, a setting's question."""

from __future__ import annotations

import json
import sys

from cli_interview_kit import Option, Question, Validator
from pydantic import ValidationError

from graftkit._core.errors import one_line
from graftkit._core.settings import Settings


def json_option(what: str) -> Option:
    """Return the ``--json`` switch that prints a result for agents."""
    return Option(dest="json", kind="switch", help=f"Print {what} as JSON.")


def print_json(document: object) -> None:
    """Print a JSON document, as ``model_dump(mode="json")`` gives it, to stdout."""
    _ = sys.stdout.write(json.dumps(document, indent=2) + "\n")


def setting_question(name: str) -> Question:
    """Return the question that asks for a setting, from its field: help and validation."""
    return Question(
        key=name,
        section="settings",
        kind="text",
        prompt=name.replace("_", " ").capitalize(),
        help=(Settings.model_fields[name].description or "").replace("``", "`"),
        default_from=name,
        validator=_validator(name),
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

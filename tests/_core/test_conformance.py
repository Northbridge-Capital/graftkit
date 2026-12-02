"""The command standard."""

from __future__ import annotations

import pytest
from cli_interview_kit import Command, Example

from graftkit._core.app import build_app
from graftkit._core.conformance import check_commands
from graftkit._core.context import Context


def test_core_commands_follow_the_standard() -> None:
    assert check_commands(build_app(Context.load(None)).commands) == []


@pytest.mark.parametrize(
    ("command", "problem"),
    [
        (Command(name="a--b", help="Fine.", run=lambda i: None), "lowercase words"),
        (Command(name="a", help="no capital.", run=lambda i: None), "capital letter"),
        (Command(name="a", help="No period", run=lambda i: None), "end with a period"),
        (Command(name="a", help="L" + "o" * 80 + ".", run=lambda i: None), "the limit is 80"),
        (
            Command(
                name="a", help="Fine.", annotations={"graftkit.agent": "run"}, run=lambda i: None
            ),
            "needs at least one example",
        ),
    ],
)
def test_rules(command: Command, problem: str) -> None:
    problems = check_commands([command])
    assert any(problem in message for message in problems), problems


def test_nested_options_are_checked() -> None:
    from cli_interview_kit import Option

    leaf = Command(
        name="leaf",
        help="A leaf.",
        options=(Option(dest="x", help="lowercase"),),
        run=lambda i: None,
    )
    group = Command(name="a", help="A group.", subcommands=(leaf,))
    assert any("`a leaf` option `x`" in message for message in check_commands([group]))


def test_an_example_is_optional_on_a_hand_off_command_or_a_group() -> None:
    hand_off = Command(name="deploy", help="Deploy.", run=lambda i: None)
    leaf = Command(
        name="leaf",
        help="A leaf.",
        annotations={"graftkit.agent": "run"},
        examples=(Example(argv=(), says="Run the leaf."),),
        run=lambda i: None,
    )
    group = Command(
        name="a", help="A group.", annotations={"graftkit.agent": "run"}, subcommands=(leaf,)
    )
    assert check_commands([hand_off, group]) == []

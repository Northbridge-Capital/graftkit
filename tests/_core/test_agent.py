"""The agent policy annotation."""

from __future__ import annotations

import pytest
from cli_interview_kit import Command

from graftkit._core.agent import AGENT_KEY, annotation_problems, policy
from graftkit._core.conformance import check_commands


def _noop(invocation: object) -> None:
    pass


def test_policy_defaults_to_hand_off() -> None:
    assert policy(Command(name="deploy", help="Deploy.", run=_noop)) == "hand-off"
    runs = Command(name="deploy", help="Deploy.", annotations={AGENT_KEY: "run"}, run=_noop)
    assert policy(runs) == "run"


@pytest.mark.parametrize(
    ("annotations", "problem"),
    [
        ({AGENT_KEY: "maybe"}, "`graftkit.agent` is `maybe`; use `run` or `hand-off`"),
        ({"graftkit.agnet": "run"}, "unknown annotation `graftkit.agnet`"),
    ],
)
def test_conformance_rejects_bad_annotations(annotations: dict[str, str], problem: str) -> None:
    command = Command(name="deploy", help="Deploy.", annotations=annotations, run=_noop)
    assert annotation_problems(command) == [problem]
    assert check_commands([command]) == [f"`deploy`: {problem}"]
    # Other apps' annotations are theirs.
    theirs = Command(name="x", help="X.", annotations={"other.key": "v"}, run=_noop)
    assert annotation_problems(theirs) == []

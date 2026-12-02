"""``describe``: every command of a root, for people and agents."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from graftkit.testing import run

from builders import command_extension, skills_root


def test_describe_reports_each_policy(graftkit_root: Callable[[str], Path]) -> None:
    result = run(
        graftkit_root(skills_root("claude")),
        "describe",
        "--json",
        extension=command_extension("deploy"),
    )
    policies = {entry["command"]: entry["agent"] for entry in json.loads(result.out)["commands"]}
    assert policies["graftkit deploy"] == "hand-off"
    hand_off = {command for command, agent in policies.items() if agent == "hand-off"}
    assert hand_off == {"graftkit deploy", "graftkit skills update", "graftkit skills promote"}


@pytest.mark.usefixtures("extension_module")
def test_describe_json_lists_core_and_extension_commands(
    graftkit_root: Callable[[str], Path],
) -> None:
    root = graftkit_root('[cli]\nextension = "fake"\n')
    result = run(root, "describe", "--json")
    assert result.code == 0
    document = json.loads(result.out)
    assert document["root"] == str(root.resolve())
    assert document["extension"] == "fake"
    by_command = {entry["command"]: entry for entry in document["commands"]}
    commands = list(by_command)
    assert commands[:5] == [
        "graftkit config",
        "graftkit config show",
        "graftkit config unset",
        "graftkit describe",
        "graftkit doctor",
    ]
    assert commands[-2:] == ["graftkit hello", "graftkit group leaf"]
    assert {"graftkit skills sync", "graftkit skills new"} <= set(commands)
    assert by_command["graftkit describe"]["origin"] == "core"
    hello = by_command["graftkit hello"]
    assert hello["origin"] == "fake"
    assert hello["asks_questions"] is True
    assert hello["describe"]["command"] == "graftkit hello --yes"
    assert hello["describe"]["questions"][0]["key"] == "name"
    doctor = by_command["graftkit doctor"]
    assert doctor["asks_questions"] is False
    assert doctor["describe"]["examples"] == [
        {"command": "graftkit doctor", "says": "Check uv, git, gh, the settings and this root."}
    ]


def test_describe_json_outside_a_root() -> None:
    document = json.loads(run(None, "describe", "--json").out)
    assert document["root"] is None
    assert document["extension"] is None

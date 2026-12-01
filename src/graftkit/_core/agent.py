"""The agent policy: whether an AI agent may run a command itself, or hands it to the user.

A command declares its policy as an annotation, ``annotations={"graftkit.agent": "run"}``. A
command without one is ``hand-off``: an agent shows the user the command instead of running it,
so a new command is safe until someone decides otherwise. ``describe --json`` reports every
command's policy, and the generated skill tells agents. The conformance check rejects any other
value, and any other ``graftkit.*`` annotation, so a typo cannot silently mean ``hand-off``.
"""

from __future__ import annotations

from typing import Literal, get_args

from cli_interview_kit import Command

from graftkit._core.identity import CLI_NAME

AGENT_KEY = f"{CLI_NAME}.agent"
"""The annotation that holds a command's agent policy."""

AgentPolicy = Literal["run", "hand-off"]

RUN = {AGENT_KEY: "run"}
"""The annotations of a command an agent may run itself."""

_PREFIX = f"{CLI_NAME}."


def policy(command: Command) -> AgentPolicy:
    """Return a command's agent policy; ``hand-off`` unless it declares ``run``."""
    return "run" if command.annotations.get(AGENT_KEY) == "run" else "hand-off"


def annotation_problems(command: Command) -> list[str]:
    """Return what is wrong with a command's ``graftkit.*`` annotations."""
    problems = [
        f"unknown annotation `{key}`"
        for key in sorted(command.annotations)
        if key.startswith(_PREFIX) and key != AGENT_KEY
    ]
    value = command.annotations.get(AGENT_KEY)
    if value is not None and value not in get_args(AgentPolicy):
        allowed = " or ".join(f"`{p}`" for p in get_args(AgentPolicy))
        problems.append(f"`{AGENT_KEY}` is `{value}`; use {allowed}")
    return problems

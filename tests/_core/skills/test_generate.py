"""The generated skill's command table, written by ``skills sync`` and read back by ``org map``."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import yaml

from graftkit._core.skills.generate import SkillCommand, generated_skill, skill_commands
from graftkit._core.skills.spec import DESCRIPTION_MAX
from graftkit._core.workflows.describe import CommandEntry, Description
from graftkit.testing import run

from builders import GENERATED_SKILL_FILE, command_extension, skills_root


def _entry(command: str, help: str, *, asks: bool = False) -> CommandEntry:
    return CommandEntry(
        command=command,
        origin="core",
        help=help,
        agent="run" if asks else "hand-off",
        asks_questions=asks,
        describe={},
    )


def test_the_command_table_reads_back_exactly() -> None:
    entries = (
        _entry("graftkit a", "Pipe | and back\\slash, escaped.", asks=True),
        _entry("graftkit b c", "Plain."),
    )
    document = Description(root=None, extension=None, problems=(), commands=entries)
    text = generated_skill(document)["SKILL.md"].decode()
    assert skill_commands(text) == (
        SkillCommand(
            command="graftkit a",
            help="Pipe | and back\\slash, escaped.",
            agent="run",
            asks_questions=True,
        ),
        SkillCommand(command="graftkit b c", help="Plain.", agent="hand-off", asks_questions=False),
    )


def test_a_synced_skill_lists_every_command_of_the_root(
    graftkit_root: Callable[[str], Path],
) -> None:
    root = graftkit_root(skills_root("claude"))
    extension = command_extension("deploy")
    assert run(root, "skills", "sync", extension=extension).code == 0
    described = run(root, "describe", "--json", extension=extension).out
    read = skill_commands((root / GENERATED_SKILL_FILE).read_text())
    assert [command.command for command in read] == [
        entry.command for entry in Description.model_validate_json(described).commands
    ]
    assert (
        SkillCommand(
            command="graftkit deploy",
            help="Deploy the bundle.",
            agent="hand-off",
            asks_questions=False,
        )
        in read
    )


def test_text_that_is_not_a_command_row_is_skipped() -> None:
    header = "| Command | What it does | Agent | Asks questions |"
    assert skill_commands(f"# A skill\n\n{header}\n|---|---|---|---|\n") == ()


def _description(commands: tuple[CommandEntry, ...]) -> str:
    document = Description(root=None, extension=None, problems=(), commands=commands)
    text = generated_skill(document)["SKILL.md"].decode()
    frontmatter = yaml.safe_load(text.split("---")[1])
    assert isinstance(frontmatter, dict)
    description = frontmatter["description"]
    assert isinstance(description, str)
    return description


def test_the_description_names_the_commands_sorted() -> None:
    description = _description(
        (
            _entry("graftkit skills sync", "S."),
            _entry("graftkit build", "B."),
            _entry("graftkit skills add", "A."),
        )
    )
    assert description.startswith("Lists this repository's `graftkit` commands")
    assert description.endswith("one of its commands: build, skills.")


def test_the_description_stays_within_the_limit() -> None:
    names = tuple(_entry(f"graftkit {'x' * 30}{i:03}", "H.") for i in range(60))
    description = _description(names)
    assert len(description) <= DESCRIPTION_MAX
    assert description.endswith(", and others.")

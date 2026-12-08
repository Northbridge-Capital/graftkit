"""The generated skill from ``skills sync``; ``org map`` reads its own-commands table back."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import yaml

from graftkit._core.skills.generate import SkillCommand, generated_skill, skill_commands
from graftkit._core.skills.spec import DESCRIPTION_MAX
from graftkit._core.workflows.describe import CommandEntry, Description
from graftkit.testing import run

from builders import GENERATED_SKILL_FILE, command_extension, skills_root


def _entry(command: str, help: str, *, asks: bool = False, origin: str = "tools") -> CommandEntry:
    return CommandEntry(
        command=command,
        origin=origin,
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
    text = generated_skill(document, None)["SKILL.md"].decode()
    assert skill_commands(text) == (
        SkillCommand(
            command="graftkit a",
            help="Pipe | and back\\slash, escaped.",
            agent="run",
            asks_questions=True,
        ),
        SkillCommand(command="graftkit b c", help="Plain.", agent="hand-off", asks_questions=False),
    )


def test_a_synced_skill_lists_only_the_root_s_own_commands(
    graftkit_root: Callable[[str], Path],
) -> None:
    root = graftkit_root(skills_root("claude"))
    extension = command_extension("deploy")
    assert run(root, "skills", "sync", extension=extension).code == 0
    described = run(root, "describe", "--json", extension=extension).out
    read = skill_commands((root / GENERATED_SKILL_FILE).read_text())
    assert [command.command for command in read] == [
        entry.command
        for entry in Description.model_validate_json(described).commands
        if entry.origin != "core"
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
    text = generated_skill(document, None)["SKILL.md"].decode()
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
    assert description.startswith("Lists which of this repository's `graftkit` commands")
    assert description.endswith("one of its commands: build, skills.")


def test_the_description_stays_within_the_limit() -> None:
    names = tuple(_entry(f"graftkit {'x' * 30}{i:03}", "H.") for i in range(60))
    description = _description(names)
    assert len(description) <= DESCRIPTION_MAX
    assert description.endswith(", and others.")


def _text(commands: tuple[CommandEntry, ...], content_repository: str | None = None) -> str:
    document = Description(root=None, extension=None, problems=(), commands=commands)
    return generated_skill(document, content_repository)["SKILL.md"].decode()


def test_the_hand_off_commands_are_listed_and_the_core_s_have_no_table() -> None:
    text = _text(
        (
            _entry("graftkit doctor", "Check.", asks=True, origin="core"),
            _entry("graftkit skills update", "Update.", origin="core"),
        )
    )
    assert "Hand these to the user instead of running them: `graftkit skills update`." in text
    assert "own commands" not in text
    assert skill_commands(text) == ()


def test_a_root_whose_commands_an_agent_may_all_run_says_so() -> None:
    text = _text((_entry("graftkit doctor", "Check.", asks=True, origin="core"),))
    assert "An agent may run every command here itself" in text


def test_shared_skills_point_to_the_root_s_content_repository() -> None:
    entries = (_entry("graftkit doctor", "Check.", asks=True, origin="core"),)
    assert "shared skill changes in `acme/skills`" in _text(entries, "acme/skills")
    assert "shared skill changes in the content repository" in _text(entries)

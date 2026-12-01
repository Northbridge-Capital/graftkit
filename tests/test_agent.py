from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest
from cli_interview_kit import Command

from graftkit import Extension
from graftkit._core.agent import AGENT_KEY, annotation_problems, policy
from graftkit._core.conformance import check_commands
from graftkit._core.skills.spec import check_skill
from graftkit.testing import run

from fake_sources import CORE


def _noop(invocation: object) -> None:
    pass


ROOT = CORE + '\n[skills]\nharnesses = ["claude"]\n'
SKILL = Path(".agents/skills/graftkit/SKILL.md")


def _extension(*names: str, annotations: dict[str, str] | None = None) -> Extension:
    def commands(repo: object) -> tuple[Command, ...]:
        return tuple(
            Command(
                name=name,
                help="Deploy the bundle.",
                annotations=annotations or {},
                run=lambda invocation: None,
            )
            for name in names
        )

    return Extension(name="acme", commands=commands)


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


def test_describe_reports_each_policy(graftkit_root: Callable[[str], Path]) -> None:
    result = run(graftkit_root(ROOT), "describe", "--json", extension=_extension("deploy"))
    policies = {entry["command"]: entry["agent"] for entry in json.loads(result.out)["commands"]}
    assert policies["graftkit deploy"] == "hand-off"
    hand_off = {command for command, agent in policies.items() if agent == "hand-off"}
    assert hand_off == {"graftkit deploy", "graftkit skills update", "graftkit skills promote"}


def test_sync_generates_a_skill_of_the_root_commands(graftkit_root: Callable[[str], Path]) -> None:
    root = graftkit_root(ROOT)
    extension = _extension("deploy")
    assert run(root, "skills", "sync", extension=extension).code == 0
    text = (root / SKILL).read_text()
    assert "| `graftkit deploy` | Deploy the bundle. | hand-off | no |" in text
    assert "| `graftkit skills sync` |" in text
    assert not [f for f in check_skill(root / SKILL.parent) if f.level == "error"]
    lock = json.loads((root / "graftkit.lock").read_text())
    assert list(lock["generated"]) == ["graftkit"]
    assert (root / ".claude/skills/graftkit").is_symlink()
    assert run(root, "skills", "sync", "--check", extension=extension).code == 0
    status = run(root, "skills", "status", extension=extension).out
    assert "generated" in status


def test_check_notices_changed_commands_and_sync_rebuilds_offline(
    graftkit_root: Callable[[str], Path],
) -> None:
    root = graftkit_root(ROOT)
    assert run(root, "skills", "sync", extension=_extension("deploy")).code == 0
    grown = _extension("deploy", "build")
    check = run(root, "skills", "sync", "--check", extension=grown)
    assert check.code == 1
    assert "the generated `graftkit` skill is out of date" in check.err
    assert run(root, "skills", "sync", extension=grown).code == 0
    assert "`graftkit build`" in (root / SKILL).read_text()
    _ = (root / SKILL).write_text("edited by hand")
    assert run(root, "skills", "sync", extension=grown).code == 0
    assert "`graftkit build`" in (root / SKILL).read_text()


def test_a_local_skill_with_the_generated_name_is_refused(
    graftkit_root: Callable[[str], Path],
) -> None:
    root = graftkit_root(ROOT)
    (root / SKILL.parent).mkdir(parents=True)
    _ = (root / SKILL).write_text("---\nname: graftkit\ndescription: Mine.\n---\n")
    result = run(root, "skills", "sync")
    assert result.code == 1
    assert "A local skill is named `graftkit`" in result.err


def test_the_generated_skill_is_not_promoted(graftkit_root: Callable[[str], Path]) -> None:
    root = graftkit_root(ROOT + '\n[settings]\ncontent_repository = "acme/skills"\n')
    assert run(root, "skills", "sync").code == 0
    result = run(root, "skills", "promote", "graftkit")
    assert result.code == 1
    assert "comes from `generated`" in result.err

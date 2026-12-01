from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest
import yaml

from graftkit.app import build_app
from graftkit.context import Context

SKILLS = '[cli]\ncore = "0.1.0"\n\n[skills]\nharnesses = ["claude", "codex"]\n'


def _run(root: Path | None, *args: str) -> int:
    return build_app(Context.load(root)).main(list(args))


def _new(root: Path, name: str, description: str = "Use when testing.") -> int:
    return _run(root, "skills", "new", "--name", name, "--description", description, "--yes")


def test_new_creates_a_valid_linked_skill(
    make_root: Callable[[str], Path], capsys: pytest.CaptureFixture[str]
) -> None:
    root = make_root(SKILLS)
    assert _new(root, "add-scraper", "Use when: adding a scraper #domain.") == 0
    text = (root / ".agents/skills/add-scraper/SKILL.md").read_text()
    frontmatter = yaml.safe_load(text.split("---")[1])
    assert frontmatter == {
        "name": "add-scraper",
        "description": "Use when: adding a scraper #domain.",
    }
    assert (root / ".claude/skills/add-scraper").is_symlink()
    assert _run(root, "skills", "sync", "--check") == 0
    assert "2 skill(s) in step for every harness (1 local)" in capsys.readouterr().err


def test_new_refuses_an_existing_or_invalid_name(
    make_root: Callable[[str], Path], capsys: pytest.CaptureFixture[str]
) -> None:
    root = make_root(SKILLS)
    assert _new(root, "a") == 0
    assert _new(root, "a") != 0
    assert _new(root, "Bad") != 0
    assert "already exists" in capsys.readouterr().err


def test_status_sync_and_validate(
    make_root: Callable[[str], Path], capsys: pytest.CaptureFixture[str]
) -> None:
    root = make_root(SKILLS)
    assert _run(root, "skills", "status") == 0
    assert "No skills" in capsys.readouterr().err
    (root / ".agents/skills/bad").mkdir(parents=True)
    _ = (root / ".agents/skills/bad/SKILL.md").write_text("---\nname: wrong\n---\nx\n")
    _ = (root / ".agents/skills/fine").mkdir()
    _ = (root / ".agents/skills/fine/SKILL.md").write_text(
        "---\nname: fine\ndescription: d\nextra: 1\n---\nx\n"
    )
    (root / ".claude/skills/stray").mkdir(parents=True)

    assert _run(root, "skills", "status") == 0
    out = capsys.readouterr()
    assert "out of step" in out.out
    assert "2 error(s)" in out.out
    assert "1 warning(s)" in out.out
    assert "would create .claude/skills/bad" in out.err

    assert _run(root, "skills", "sync", "--check") == 1
    assert "link change(s) pending" in capsys.readouterr().err
    assert not (root / ".claude/skills/bad").exists()

    assert _run(root, "skills", "sync") == 1
    err = capsys.readouterr().err
    assert "linked .claude/skills/bad" in err
    assert "stray entry or entries" in err
    assert "2 skill error(s)" in err

    assert _run(root, "skills", "validate") == 1
    assert "must match the folder name" in capsys.readouterr().err
    (root / ".agents/skills/bad/SKILL.md").unlink()
    (root / ".agents/skills/bad").rmdir()
    assert _run(root, "skills", "validate") == 0


def test_skills_need_a_root_and_a_table(
    make_root: Callable[[str], Path], capsys: pytest.CaptureFixture[str]
) -> None:
    assert _run(None, "skills", "status") == 1
    assert "inside a repository" in capsys.readouterr().err
    assert _run(make_root('[cli]\ncore = "0.1.0"\n'), "skills", "status") == 1
    assert "no [skills] table" in capsys.readouterr().err


def test_new_questions_document(
    make_root: Callable[[str], Path], capsys: pytest.CaptureFixture[str]
) -> None:
    assert _run(make_root(SKILLS), "skills", "new", "--questions") == 0
    document = json.loads(capsys.readouterr().out)
    assert [question["key"] for question in document["questions"]] == ["name", "description"]


def test_duplicate_harness_is_rejected(make_root: Callable[[str], Path]) -> None:
    context = Context.load(make_root('[cli]\ncore = "0.1.0"\n[skills]\nharnesses = ["pi", "pi"]\n'))
    assert "list each harness once" in context.problems[0]


@pytest.mark.parametrize("description", ["true", "null", "123", "no"])
def test_new_keeps_a_description_yaml_would_read_as_another_type(
    make_root: Callable[[str], Path], description: str
) -> None:
    root = make_root(SKILLS)
    assert _new(root, "plain", description) == 0
    text = (root / ".agents/skills/plain/SKILL.md").read_text()
    assert yaml.safe_load(text.split("---")[1])["description"] == description
    assert _run(root, "skills", "validate") == 0

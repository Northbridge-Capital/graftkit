from __future__ import annotations

import os
from pathlib import Path
from typing import get_args

import pytest
from cli_interview_kit import CliError

from graftkit._core.skills.harness import HARNESSES, HarnessName
from graftkit._core.skills.links import apply_links, link_target, plan_links, skill_names


def _canonical(root: Path, *names: str) -> None:
    for name in names:
        (root / ".agents" / "skills" / name).mkdir(parents=True)


def _kinds(root: Path, harnesses: tuple[str, ...]) -> list[tuple[str, str]]:
    plan = plan_links(root, harnesses, skill_names(root))  # pyright: ignore[reportArgumentType]
    return [(change.kind, change.path) for change in plan.changes]


def test_skill_names_ignore_hidden_files_and_links(tmp_path: Path) -> None:
    assert skill_names(tmp_path) == []
    _canonical(tmp_path, "b", "a", ".hidden")
    _ = (tmp_path / ".agents" / "skills" / "file.md").write_text("x")
    (tmp_path / ".agents" / "skills" / "link").symlink_to("a")
    assert skill_names(tmp_path) == ["a", "b"]


def test_link_target() -> None:
    assert link_target(".claude/skills", "x") == "../../.agents/skills/x"


def test_create_then_in_step(tmp_path: Path) -> None:
    _canonical(tmp_path, "a", "b")
    assert _kinds(tmp_path, ("claude", "codex")) == [
        ("create", ".claude/skills/a"),
        ("create", ".claude/skills/b"),
    ]
    apply_links(tmp_path, plan_links(tmp_path, ("claude",), ["a", "b"]))
    assert (tmp_path / ".claude" / "skills" / "a").resolve() == (
        tmp_path / ".agents" / "skills" / "a"
    ).resolve()
    assert _kinds(tmp_path, ("claude",)) == []


def test_native_harnesses_need_no_links(tmp_path: Path) -> None:
    _canonical(tmp_path, "a")
    assert _kinds(tmp_path, ("codex", "pi", "copilot")) == []


def test_removed_skill_and_dropped_harness_unlink(tmp_path: Path) -> None:
    _canonical(tmp_path, "a", "b")
    apply_links(tmp_path, plan_links(tmp_path, ("claude",), ["a", "b"]))
    (tmp_path / ".agents" / "skills" / "b").rmdir()
    assert _kinds(tmp_path, ("claude",)) == [("remove", ".claude/skills/b")]
    assert _kinds(tmp_path, ()) == [("remove", ".claude/skills/a"), ("remove", ".claude/skills/b")]
    apply_links(tmp_path, plan_links(tmp_path, (), []))
    assert list((tmp_path / ".claude" / "skills").iterdir()) == []


def test_wrong_target_is_replaced(tmp_path: Path) -> None:
    _canonical(tmp_path, "a")
    (tmp_path / ".claude" / "skills").mkdir(parents=True)
    (tmp_path / ".claude" / "skills" / "a").symlink_to(tmp_path / ".agents" / "skills" / "a")
    assert _kinds(tmp_path, ("claude",)) == [("replace", ".claude/skills/a")]
    apply_links(tmp_path, plan_links(tmp_path, ("claude",), ["a"]))
    assert os.readlink(tmp_path / ".claude" / "skills" / "a") == "../../.agents/skills/a"


def test_strays_are_reported_not_touched(tmp_path: Path) -> None:
    _canonical(tmp_path, "a")
    links = tmp_path / ".claude" / "skills"
    (links / "a").mkdir(parents=True)
    (links / "own").mkdir()
    (links / "elsewhere").symlink_to(tmp_path)
    plan = plan_links(tmp_path, ("claude",), ["a"])
    assert plan.changes == ()
    reasons = {stray.path: stray.reason for stray in plan.strays}
    assert "Blocks the link for skill `a`" in reasons[".claude/skills/a"]
    assert "Not managed" in reasons[".claude/skills/own"]
    assert "Links outside" in reasons[".claude/skills/elsewhere"]


def test_whole_folder_link_is_stray(tmp_path: Path) -> None:
    _canonical(tmp_path, "a")
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "skills").symlink_to("../.agents/skills")
    plan = plan_links(tmp_path, ("claude",), ["a"])
    assert plan.changes == ()
    assert plan.strays[0].path == ".claude/skills"


def test_symlink_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _canonical(tmp_path, "a")

    def refuse(*args: object, **kwargs: object) -> None:
        raise OSError(1, "Operation not permitted")

    monkeypatch.setattr(Path, "symlink_to", refuse)
    with pytest.raises(CliError, match="Developer Mode"):
        apply_links(tmp_path, plan_links(tmp_path, ("claude",), ["a"]))


def test_content_helpers(tmp_path: Path) -> None:
    from graftkit._core.skills.content import read_folder, remove_folder, write_folder

    write_folder(tmp_path / "s", {"a/b.md": b"1", "c": b"2"})
    assert read_folder(tmp_path / "s") == {"a/b.md": b"1", "c": b"2"}
    _ = (tmp_path / "file").write_text("x")
    remove_folder(tmp_path / "file")
    remove_folder(tmp_path / "missing")
    remove_folder(tmp_path / "s")
    assert list(tmp_path.iterdir()) == []


def test_the_harness_table_lists_exactly_the_harness_names() -> None:
    assert set(HARNESSES) == set(get_args(HarnessName))

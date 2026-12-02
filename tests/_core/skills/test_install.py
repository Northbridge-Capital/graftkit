"""Installing skills: only what the lock owns changes, and hand edits need ``force``."""

from __future__ import annotations

from pathlib import Path

import pytest
from cli_interview_kit import CliError

from graftkit._core.skills.content import content_hash, read_folder, write_folder
from graftkit._core.skills.install import apply_install, drift, plan_install
from graftkit._core.skills.lock import Lock, LockedSource
from graftkit._core.skills.resolve import Resolution, Wanted

SKILLS = ".agents/skills"
OLD = {"SKILL.md": b"old"}
NEW = {"SKILL.md": b"new"}


def _lock(**skills: dict[str, bytes]) -> Lock:
    """Return a lock in which source ``shared`` owns ``skills``."""
    source = LockedSource(
        repository="acme/skills",
        tag="v1",
        commit="c" * 40,
        skills={name: content_hash(files) for name, files in skills.items()},
    )
    return Lock(inputs="x", sources={"shared": source})


def _resolution(
    licenses: dict[str, dict[str, bytes]] | None = None, **skills: dict[str, bytes]
) -> Resolution:
    """Return a resolution wanting ``skills`` from source ``shared``."""
    wanted = {
        name: Wanted(source="shared", files=files, hash=content_hash(files))
        for name, files in skills.items()
    }
    return Resolution(skills=wanted, licenses=licenses or {}, lock=_lock(**skills))


def _write(root: Path, name: str, files: dict[str, bytes]) -> None:
    """Write a skill folder."""
    write_folder(root / SKILLS / name, files)


def test_no_lock_means_no_drift(tmp_path: Path) -> None:
    assert drift(tmp_path, None) == []


def test_drift_reports_missing_and_modified_skills(tmp_path: Path) -> None:
    _write(tmp_path, "edited", NEW)
    _write(tmp_path, "intact", OLD)
    found = drift(tmp_path, _lock(edited=OLD, gone=OLD, intact=OLD))
    assert [(d.name, d.state) for d in found] == [("edited", "modified"), ("gone", "missing")]


def test_plan_adds_updates_and_removes_only_what_the_lock_owns(tmp_path: Path) -> None:
    _write(tmp_path, "kept", OLD)
    _write(tmp_path, "dropped", OLD)
    _write(tmp_path, "local", OLD)
    changes = plan_install(tmp_path, _lock(kept=OLD, dropped=OLD), _resolution(kept=NEW, added=NEW))
    assert [(c.kind, c.name) for c in changes] == [
        ("add", "added"),
        ("remove", "dropped"),
        ("update", "kept"),
    ]


def test_a_local_skill_with_a_wanted_name_is_refused(tmp_path: Path) -> None:
    _write(tmp_path, "local", OLD)
    with pytest.raises(CliError, match="Local skills have the names of source skills: `local`"):
        _ = plan_install(tmp_path, None, _resolution(local=NEW))


def test_an_identical_local_skill_is_adopted(tmp_path: Path) -> None:
    _write(tmp_path, "promoted", NEW)
    assert plan_install(tmp_path, None, _resolution(promoted=NEW)) == []


def test_a_hand_edit_is_replaced_only_with_force(tmp_path: Path) -> None:
    _write(tmp_path, "edited", {"SKILL.md": b"by hand"})
    lock = _lock(edited=OLD)
    with pytest.raises(CliError, match="edited by hand: edited"):
        _ = plan_install(tmp_path, lock, _resolution(edited=NEW))
    changes = plan_install(tmp_path, lock, _resolution(edited=NEW), force=True)
    assert [(c.kind, c.name) for c in changes] == [("update", "edited")]


def test_apply_writes_the_changes_and_the_licenses(tmp_path: Path) -> None:
    _write(tmp_path, "dropped", OLD)
    _write(tmp_path, "local", OLD)
    old_license = tmp_path / ".agents" / "licenses" / "gone"
    write_folder(old_license, {"LICENSE": b"old"})
    lock = Lock(
        inputs="x",
        sources={
            "gone": LockedSource(repository="a/b", tag="v1", commit="c" * 40, skills={}),
            **_lock(dropped=OLD).sources,
        },
    )
    resolution = _resolution({"vendor": {"LICENSE": b"MIT"}}, added=NEW)
    apply_install(tmp_path, lock, resolution, plan_install(tmp_path, lock, resolution))
    assert read_folder(tmp_path / SKILLS / "added") == NEW
    assert not (tmp_path / SKILLS / "dropped").exists()
    assert read_folder(tmp_path / SKILLS / "local") == OLD
    assert not old_license.exists()
    assert read_folder(tmp_path / ".agents" / "licenses" / "vendor") == {"LICENSE": b"MIT"}


def test_apply_removes_an_empty_licenses_folder(tmp_path: Path) -> None:
    lock = Lock(
        inputs="x",
        sources={"gone": LockedSource(repository="a/b", tag="v1", commit="c" * 40, skills={})},
    )
    write_folder(tmp_path / ".agents" / "licenses" / "gone", {"LICENSE": b"old"})
    apply_install(tmp_path, lock, _resolution(), [])
    assert not (tmp_path / ".agents" / "licenses").exists()

"""Reading, writing and hashing skill folders."""

from __future__ import annotations

from pathlib import Path


def test_content_helpers(tmp_path: Path) -> None:
    from graftkit._core.skills.content import read_folder, remove_folder, write_folder

    write_folder(tmp_path / "s", {"a/b.md": b"1", "c": b"2"})
    assert read_folder(tmp_path / "s") == {"a/b.md": b"1", "c": b"2"}
    _ = (tmp_path / "file").write_text("x")
    remove_folder(tmp_path / "file")
    remove_folder(tmp_path / "missing")
    remove_folder(tmp_path / "s")
    assert list(tmp_path.iterdir()) == []

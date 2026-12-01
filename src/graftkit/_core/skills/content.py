"""A skill's files in memory, their content hash, and reading them from disk.

The hash covers every file's path and bytes, so it changes when any file is added, removed,
renamed or edited. It is what the lock trusts: tags are labels and can move.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from pathlib import Path

Files = Mapping[str, bytes]
"""A skill's files by path relative to the skill folder, with forward slashes."""


def content_hash(files: Files) -> str:
    """Return the content hash of a skill's files."""
    digest = hashlib.sha256()
    for path in sorted(files):
        data = files[path]
        digest.update(f"{path}\0{len(data)}\0".encode())
        digest.update(data)
    return f"sha256:{digest.hexdigest()}"


def read_folder(folder: Path) -> dict[str, bytes]:
    """Return every file under a folder by relative path, following no links."""
    if not folder.is_dir():
        return {}
    return {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in sorted(folder.rglob("*"))
        if path.is_file() and not path.is_symlink()
    }


def write_folder(folder: Path, files: Files) -> None:
    """Replace a folder's content with exactly the given files."""
    remove_folder(folder)
    for path, data in files.items():
        target = folder / path
        target.parent.mkdir(parents=True, exist_ok=True)
        _ = target.write_bytes(data)


def remove_folder(folder: Path) -> None:
    """Delete a folder and everything in it, if it exists."""
    if not folder.exists() and not folder.is_symlink():
        return
    if folder.is_symlink() or folder.is_file():
        folder.unlink()
        return
    for path in sorted(folder.rglob("*"), key=lambda p: len(p.parts), reverse=True):
        if path.is_dir() and not path.is_symlink():
            path.rmdir()
        else:
            path.unlink()
    folder.rmdir()

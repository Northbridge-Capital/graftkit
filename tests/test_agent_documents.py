"""The documents agents read, pinned by snapshots: ``describe --json`` and the generated skill.

When a change to either is intended, regenerate the snapshots with
``UPDATE_SNAPSHOTS=1 uv run pytest tests/test_agent_documents.py`` and review the diff; raise
``DESCRIBE_FORMAT_VERSION`` if a field of ``describe --json`` changed meaning or was removed.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

from graftkit.testing import run

from fake_sources import CORE

SNAPSHOTS = Path(__file__).parent / "snapshots"
ROOT = CORE + '\n[skills]\nharnesses = ["codex"]\n'


def _matches(name: str, text: str) -> None:
    snapshot = SNAPSHOTS / name
    if os.environ.get("UPDATE_SNAPSHOTS"):
        _ = snapshot.write_text(text, encoding="utf-8")
    assert text == snapshot.read_text(encoding="utf-8")


def test_describe_matches_the_snapshot() -> None:
    result = run(None, "describe", "--json")
    assert result.code == 0
    _matches("describe.json", result.out)


def test_the_generated_skill_matches_the_snapshot(graftkit_root: Callable[[str], Path]) -> None:
    root = graftkit_root(ROOT)
    assert run(root, "skills", "sync").code == 0
    _matches("generated-skill.md", (root / ".agents/skills/graftkit/SKILL.md").read_text())

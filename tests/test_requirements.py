"""Every test docs/requirements.md names exists, so the table cannot point to a renamed test."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

TESTS = Path(__file__).parent
REQUIREMENTS = (TESTS.parent / "docs" / "requirements.md").read_text()
NAMED = sorted(set(re.findall(r"`(test_\w+)`", REQUIREMENTS)))
DEFINED = {
    name
    for path in TESTS.rglob("test_*.py")
    for name in re.findall(r"^\s*def (test_\w+)", path.read_text(), re.M)
}


def test_the_requirements_name_tests() -> None:
    assert NAMED


@pytest.mark.parametrize("name", NAMED)
def test_each_named_test_exists(name: str) -> None:
    assert name in DEFINED, f"docs/requirements.md names {name}, which no test defines"

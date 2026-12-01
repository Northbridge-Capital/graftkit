"""The harness table."""

from __future__ import annotations

from typing import get_args

from graftkit._core.skills.harness import HARNESSES, HarnessName


def test_the_harness_table_lists_exactly_the_harness_names() -> None:
    assert set(HARNESSES) == set(get_args(HarnessName))

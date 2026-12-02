"""Names derived from the tool's name: environment variables and per-user folders."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import pytest

from graftkit._core.identity import env_var, user_folder


def test_env_var_prefixes_and_upper_cases_the_name() -> None:
    assert env_var("root") == "GRAFTKIT_ROOT"


@pytest.mark.parametrize(
    ("kind", "variable", "default"),
    [("config", "XDG_CONFIG_HOME", ".config"), ("cache", "XDG_CACHE_HOME", ".cache")],
)
def test_user_folder_follows_xdg_then_the_home_folder(
    kind: Literal["config", "cache"],
    variable: str,
    default: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv(variable, str(tmp_path))
    assert user_folder(kind) == tmp_path / "graftkit"
    monkeypatch.delenv(variable)
    assert user_folder(kind) == Path.home() / default / "graftkit"

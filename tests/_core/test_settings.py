"""The settings layers."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from cli_interview_kit import CliError

from graftkit._core.root import Repo
from graftkit._core.settings import CONFIG_ENV, Settings, load_settings, user_config_path
from graftkit.testing import run

from builders import CORE


@pytest.fixture
def bare(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """No settings from the environment; a user config file at a known path."""
    monkeypatch.delenv("GRAFTKIT_CONTENT_REPOSITORY")
    path = tmp_path / "user.toml"
    monkeypatch.setenv(CONFIG_ENV, str(path))
    return path


def test_layers_override_in_order(
    bare: Path, monkeypatch: pytest.MonkeyPatch, graftkit_root: Callable[[str], Path]
) -> None:
    assert load_settings().settings == Settings()
    _ = bare.write_text('content_repository = "user/skills"\n')
    assert load_settings().settings.content_repository == "user/skills"
    root = graftkit_root(CORE + '[settings]\ncontent_repository = "repo/skills"\n')
    assert Repo.load(root).settings.content_repository == "repo/skills"
    monkeypatch.setenv("GRAFTKIT_CONTENT_REPOSITORY", "env/skills")
    assert Repo.load(root).settings.content_repository == "env/skills"


@pytest.mark.usefixtures("bare")
def test_require_says_how_to_set_it() -> None:
    with pytest.raises(CliError, match=r"GRAFTKIT_CONTENT_REPOSITORY; `graftkit config` asks"):
        _ = Settings().require("content_repository")
    assert Settings(content_repository="a/b").require("content_repository") == "a/b"


@pytest.mark.parametrize(
    ("layer", "message"),
    [
        ("user", "Invalid settings in"),
        ("user-toml", "Cannot read"),
        ("env", "Invalid settings in the environment"),
    ],
)
def test_invalid_layers(
    bare: Path, monkeypatch: pytest.MonkeyPatch, layer: str, message: str
) -> None:
    if layer == "user":
        _ = bare.write_text('unknown = "x"\n')
    elif layer == "user-toml":
        _ = bare.write_text("[broken\n")
    else:
        monkeypatch.setenv("GRAFTKIT_CONTENT_REPOSITORY", "not a repository")
    with pytest.raises(CliError, match=message):
        _ = load_settings()


def test_invalid_root_settings(graftkit_root: Callable[[str], Path]) -> None:
    root = graftkit_root(CORE + "[settings]\nunknown = 1\n")
    with pytest.raises(CliError, match=r"settings\.unknown"):
        _ = Repo.load(root)


def test_user_config_path(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv(CONFIG_ENV)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert user_config_path() == tmp_path / "graftkit" / "config.toml"
    monkeypatch.delenv("XDG_CONFIG_HOME")
    assert user_config_path() == Path.home() / ".config" / "graftkit" / "config.toml"


@pytest.mark.usefixtures("bare")
def test_commands_explain_a_missing_setting(graftkit_root: Callable[[str], Path]) -> None:
    sources = CORE + '[skills]\n[skills.sources.shared]\nversion = "v1"\n'
    result = run(graftkit_root(sources), "skills", "sync")
    assert result.code == 1
    assert "`content_repository` is not set" in result.err


def test_bad_user_config_outside_a_root(
    bare: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from graftkit._core.launcher import main

    _ = bare.write_text("[broken\n")
    monkeypatch.chdir(tmp_path)
    assert main(["describe"]) == 0
    assert "Cannot read" in capsys.readouterr().err

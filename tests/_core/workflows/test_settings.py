"""``config``: ask for the settings, write one layer, show where each value comes from."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from graftkit._core.settings import Settings, user_settings_path
from graftkit.testing import run

from builders import CORE

USER_CONFIG = '# my settings\norganisation = "old"  # the org\n'
ROOT_SETTINGS = CORE + '\n[settings]\n# shared with the team\ngit_name = "Team Bot"\n'


@pytest.fixture
def user() -> Path:
    path = user_settings_path()
    _ = path.write_text(USER_CONFIG)
    return path


def test_config_writes_the_user_config_and_keeps_its_comments(user: Path) -> None:
    result = run(None, "config", "--organisation", "acme", "--git-email", "ada@acme.example")
    assert result.code == 0, result.err
    assert f"Set organisation, git_email in {user}" in result.err
    text = user.read_text()
    assert "# my settings" in text
    assert 'organisation = "acme"  # the org' in text
    assert 'git_email = "ada@acme.example"' in text


def test_config_with_root_writes_the_root_s_settings(
    graftkit_root: Callable[[str], Path], user: Path
) -> None:
    root = graftkit_root(ROOT_SETTINGS)
    result = run(root, "config", "--in-root", "--organisation", "acme")
    assert result.code == 0, result.err
    text = (root / "graftkit.toml").read_text()
    assert "# shared with the team" in text
    assert 'organisation = "acme"' in text.split("[settings]")[1]
    assert user.read_text() == USER_CONFIG


def test_each_question_defaults_to_the_value_in_the_layer_written(
    graftkit_root: Callable[[str], Path], user: Path
) -> None:
    root = graftkit_root(ROOT_SETTINGS)
    before = (root / "graftkit.toml").read_text()
    for args in (("config",), ("config", "--in-root")):
        result = run(root, *args)
        assert result.code == 0, result.err
        assert "Nothing changed." in result.err
    assert (root / "graftkit.toml").read_text() == before
    assert user.read_text() == USER_CONFIG


def test_config_refuses_a_value_the_setting_does_not_allow() -> None:
    result = run(None, "config", "--git-email", "not an email")
    assert result.code == 1
    assert "--git-email 'not an email': git_email: String should match pattern" in result.err
    assert not user_settings_path().exists()


def test_config_outside_a_root_cannot_write_one() -> None:
    result = run(None, "config", "--in-root", "--organisation", "acme")
    assert result.code == 1
    assert "Only a root has [settings]" in result.err


def test_config_says_when_a_later_layer_still_overrides(
    graftkit_root: Callable[[str], Path],
) -> None:
    root = graftkit_root(ROOT_SETTINGS)
    result = run(root, "config", "--content-repository", "me/skills", "--git-name", "Ada")
    assert result.code == 0, result.err
    assert "content_repository is still overridden by GRAFTKIT_CONTENT_REPOSITORY." in result.err
    assert "git_name is still overridden by [settings] in graftkit.toml." in result.err


@pytest.mark.usefixtures("user")
def test_show_says_which_layer_each_value_comes_from(
    graftkit_root: Callable[[str], Path],
) -> None:
    root = graftkit_root(ROOT_SETTINGS)
    result = run(root, "config", "show", "--json")
    assert result.code == 0, result.err
    layers = {
        setting["name"]: (setting["value"], setting["layer"]) for setting in json.loads(result.out)
    }
    assert layers == {
        "content_repository": ("example/agent-skills", "environment"),
        "organisation": ("old", "user"),
        "git_name": ("Team Bot", "root"),
        "git_email": (None, "default"),
    }
    table = run(root, "config", "show").out
    assert "Team Bot" in table
    assert "environment" in table


def test_unset_removes_a_value_from_one_layer(
    graftkit_root: Callable[[str], Path], user: Path
) -> None:
    root = graftkit_root(ROOT_SETTINGS)
    removed = run(root, "config", "unset", "organisation")
    assert removed.code == 0, removed.err
    assert f"Removed organisation from {user}" in removed.err
    assert user.read_text() == "# my settings\n"
    assert "not set there" in run(root, "config", "unset", "organisation").err
    assert run(root, "config", "unset", "git_name", "--in-root").code == 0
    assert "git_name" not in (root / "graftkit.toml").read_text()
    assert run(root, "config", "unset", "nothing").code == 2


def test_every_setting_is_asked_from_its_field() -> None:
    document = json.loads(run(None, "config", "--questions").out)
    questions = {question["key"]: question for question in document["questions"]}
    assert list(questions) == ["in_root", *Settings.model_fields]
    for name, field in Settings.model_fields.items():
        assert questions[name]["help"] == (field.description or "").replace("``", "`")
        assert questions[name]["validator"] == "valid_setting"

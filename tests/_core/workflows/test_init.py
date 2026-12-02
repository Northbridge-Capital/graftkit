"""``init``: making a folder a root."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest
import yaml

from graftkit import __version__
from graftkit.testing import run


def test_init_writes_a_root_and_ci_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    result = run(None, "init", "--harnesses", "claude", "--content-repository", "a/skills", "--yes")
    assert result.code == 0, result.err
    config = tomllib.loads((tmp_path / "graftkit.toml").read_text())
    assert config["skills"] == {"harnesses": ["claude"]}
    assert config["settings"]["content_repository"] == "a/skills"
    assert config["cli"]["core"] == __version__
    workflow = (tmp_path / ".github/workflows/graftkit.yml").read_text()
    steps = yaml.safe_load(workflow)["jobs"]["skills"]["steps"]
    assert steps[-1]["run"] == f'uvx --from "graftkit=={__version__}" graftkit skills sync --check'
    assert "secrets" not in workflow
    assert run(tmp_path, "init", "--yes").code == 1


def test_init_without_workflow_or_content(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GRAFTKIT_CONTENT_REPOSITORY")
    result = run(None, "init", "--no-workflow", "--yes")
    assert result.code == 0, result.err
    assert not (tmp_path / ".github").exists()
    config = tomllib.loads((tmp_path / "graftkit.toml").read_text())
    assert "settings" not in config
    assert len(config["skills"]["harnesses"]) == 6
    (tmp_path / "graftkit.toml").unlink()
    (tmp_path / ".github/workflows").mkdir(parents=True)
    _ = (tmp_path / ".github/workflows/graftkit.yml").write_text("mine")
    result = run(None, "init", "--yes")
    assert result.code == 1
    assert "exist already" in result.err
    result = run(None, "init", "--content-repository", "not a repo", "--yes")
    assert result.code == 1
    assert "--content-repository 'not a repo'" in result.err

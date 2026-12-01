from __future__ import annotations

import json
import tomllib
from collections.abc import Callable
from pathlib import Path

import pytest

from graftkit._core.context import Context
from graftkit._core.launcher import run_here
from graftkit.testing import FakeGitHub

from fake_sources import CORE, VENDOR_REPO, OfflineFetcher, content_release, standard

BASE = CORE + '\n[skills]\nharnesses = ["claude", "codex"]  # keep this comment\n'
SHARED = '\n[skills.sources.shared]\nversion = "v1.0.0"\nbundles = ["common"]\n'


class Cli:
    """Runs commands in this process against the test's fake GitHub, which a test can swap."""

    def __init__(self, github: FakeGitHub) -> None:
        self.github = github

    def run(self, root: Path, *args: str) -> int:
        return run_here(Context.load(root, self.github), args)


@pytest.fixture
def fetcher() -> FakeGitHub:
    return standard()


@pytest.fixture
def cli(fetcher: FakeGitHub) -> Cli:
    return Cli(fetcher)


def _sources(root: Path) -> dict[str, object]:
    return tomllib.loads((root / "graftkit.toml").read_text())["skills"].get("sources", {})


def _installed(root: Path) -> list[str]:
    return sorted(p.name for p in (root / ".agents/skills").iterdir())


def test_sync_installs_locks_links_and_then_checks_offline(
    cli: Cli,
    graftkit_root: Callable[[str], Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = graftkit_root(BASE + SHARED)
    assert cli.run(root, "skills", "sync") == 0
    assert _installed(root) == ["alpha", "git-commit", "graftkit"]
    assert (root / ".claude/skills/alpha").is_symlink()
    assert (root / ".agents/licenses/acme/LICENSE").read_bytes() == b"Apache-2.0"
    lock = json.loads((root / "graftkit.lock").read_text())
    assert lock["sources"]["acme"]["pinned_by"] == "shared@v1.0.0"
    assert "installed alpha (acme)" in capsys.readouterr().err

    cli.github = OfflineFetcher()
    assert cli.run(root, "skills", "sync", "--check") == 0
    assert cli.run(root, "skills", "sync") == 0
    assert cli.run(root, "skills", "status") == 0
    out = capsys.readouterr().out
    assert "acme" in out
    assert "v1.0.0" in out


def test_drift_is_caught_and_only_force_replaces_edits(
    cli: Cli,
    graftkit_root: Callable[[str], Path],
    fetcher: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = graftkit_root(BASE + SHARED)
    assert cli.run(root, "skills", "sync") == 0
    skill = root / ".agents/skills/alpha/SKILL.md"
    _ = skill.write_text("edited")
    cli.github = OfflineFetcher()
    assert cli.run(root, "skills", "sync", "--check") == 1
    assert "alpha (acme) is modified" in capsys.readouterr().err
    assert cli.run(root, "skills", "status") == 0
    assert "modified" in capsys.readouterr().out

    cli.github = fetcher
    assert cli.run(root, "skills", "sync") == 1
    assert "edited by hand: alpha" in capsys.readouterr().err
    assert skill.read_text() == "edited"
    assert cli.run(root, "skills", "sync", "--force") == 0
    assert skill.read_text() != "edited"

    (root / ".agents/skills/git-commit/SKILL.md").unlink()
    assert cli.run(root, "skills", "sync") == 0
    assert (root / ".agents/skills/git-commit/SKILL.md").is_file()


def test_stale_lock_fails_check(
    cli: Cli,
    graftkit_root: Callable[[str], Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = graftkit_root(BASE + SHARED)
    cli.github = OfflineFetcher()
    assert cli.run(root, "skills", "sync", "--check") == 1
    assert "out of date" in capsys.readouterr().err
    assert cli.run(root, "skills", "status") == 0
    assert "out of date" in capsys.readouterr().err


def test_local_skill_with_a_source_name_is_never_overwritten(
    cli: Cli, graftkit_root: Callable[[str], Path], capsys: pytest.CaptureFixture[str]
) -> None:
    root = graftkit_root(BASE + SHARED)
    (root / ".agents/skills/alpha").mkdir(parents=True)
    _ = (root / ".agents/skills/alpha/SKILL.md").write_text("mine")
    assert cli.run(root, "skills", "sync") == 1
    assert "Local skills have the names of source skills: `alpha` (acme)" in capsys.readouterr().err
    assert (root / ".agents/skills/alpha/SKILL.md").read_text() == "mine"
    assert not (root / "graftkit.lock").exists()


def test_add_remove_and_local_skills_survive(
    cli: Cli, graftkit_root: Callable[[str], Path], capsys: pytest.CaptureFixture[str]
) -> None:
    root = graftkit_root(BASE)
    assert cli.run(root, "skills", "new", "--name", "mine", "--description", "Mine.", "--yes") == 0
    assert cli.run(root, "skills", "add", "shared", "--bundle", "common") == 0
    assert _sources(root) == {"shared": {"version": "v1.0.0", "bundles": ["common"]}}
    assert "# keep this comment" in (root / "graftkit.toml").read_text()
    assert _installed(root) == ["alpha", "git-commit", "graftkit", "mine"]

    assert cli.run(root, "skills", "add", "acme", "beta") == 0
    assert _sources(root)["acme"] == {"version": "v1", "skills": ["beta"]}
    assert _installed(root) == ["alpha", "beta", "git-commit", "graftkit", "mine"]

    assert cli.run(root, "skills", "remove", "acme", "alpha") == 0
    shared = _sources(root)["shared"]
    assert isinstance(shared, dict)
    assert shared["exclude"] == ["acme/alpha"]
    assert _installed(root) == ["beta", "git-commit", "graftkit", "mine"]

    assert cli.run(root, "skills", "add", "acme", "alpha") == 0
    assert "exclude" not in _sources(root)["shared"]  # pyright: ignore[reportOperatorIssue]

    assert cli.run(root, "skills", "add", "acme", "--all") == 0
    assert _sources(root)["acme"] == {"version": "v1", "skills": ["*"]}
    assert cli.run(root, "skills", "remove", "acme", "gamma") == 0
    assert _sources(root)["acme"] == {"version": "v1", "skills": ["*"], "exclude": ["gamma"]}
    assert cli.run(root, "skills", "add", "acme", "gamma") == 0
    assert _sources(root)["acme"] == {"version": "v1", "skills": ["*"]}

    assert cli.run(root, "skills", "remove", "shared") == 1
    assert "Remove the vendor sources first" in capsys.readouterr().err
    assert cli.run(root, "skills", "remove", "acme") == 0
    assert cli.run(root, "skills", "remove", "shared", "git-commit", "--bundle", "common") == 0
    assert cli.run(root, "skills", "remove", "shared") == 0
    assert _installed(root) == ["graftkit", "mine"]
    lock = json.loads((root / "graftkit.lock").read_text())
    assert (lock["sources"], list(lock["generated"])) == ({}, ["graftkit"])
    assert not (root / ".agents/licenses").exists()


def test_add_and_remove_errors(
    cli: Cli, graftkit_root: Callable[[str], Path], capsys: pytest.CaptureFixture[str]
) -> None:
    root = graftkit_root(BASE)
    assert cli.run(root, "skills", "add", "acme", "alpha") == 1
    assert "add `shared` first" in capsys.readouterr().err
    for args, message in [
        (("add", "shared"), "Name skills or --bundle"),
        (("add", "shared", "--all"), "--all is for vendors"),
        (("remove", "acme"), "no source `acme`"),
    ]:
        assert cli.run(root, "skills", *args) == 1
        assert message in capsys.readouterr().err
    assert cli.run(root, "skills", "add", "shared", "--bundle", "common") == 0
    for args, message in [
        (("add", "acme"), "Name skills, or --all"),
        (("add", "acme", "x", "--bundle", "b"), "--bundle is for `shared`"),
        (("add", "other", "x"), "not on the allow-list"),
        (("remove", "acme", "--bundle", "b"), "--bundle is for `shared`"),
        (("remove", "shared", "--bundle", "nope"), "does not use bundles: nope"),
        (("add", "shared", "--bundle", "nope"), "no bundle `nope`"),
    ]:
        assert cli.run(root, "skills", *args) == 1, args
        assert message in capsys.readouterr().err
    assert _sources(root) == {"shared": {"version": "v1.0.0", "bundles": ["common"]}}


def test_update_moves_pins_and_syncs(
    cli: Cli,
    graftkit_root: Callable[[str], Path],
    fetcher: FakeGitHub,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = graftkit_root(
        BASE + SHARED + '\n[skills.sources.acme]\nversion = "v1"\nskills = ["beta"]\n'
    )
    assert cli.run(root, "skills", "sync") == 0
    assert cli.run(root, "skills", "update") == 0
    assert "acme: v1 -> v2" in capsys.readouterr().err
    assert _sources(root)["acme"] == {"version": "v2", "skills": ["beta"]}
    lock = json.loads((root / "graftkit.lock").read_text())
    assert lock["sources"]["acme"]["overrides"] == "v1"
    assert cli.run(root, "skills", "status") == 0
    assert "over the reviewed v1" in capsys.readouterr().err

    _ = content_release(fetcher, "v1.1.0")
    assert cli.run(root, "skills", "update", "shared") == 0
    shared = _sources(root)["shared"]
    assert isinstance(shared, dict)
    assert shared["version"] == "v1.1.0"
    assert cli.run(root, "skills", "update", "acme", "--to", "v1") == 0
    assert _sources(root)["acme"] == {"version": "v1", "skills": ["beta"]}
    assert cli.run(root, "skills", "update", "shared") == 0
    assert "already at its latest" in capsys.readouterr().err


def test_update_errors(
    cli: Cli, graftkit_root: Callable[[str], Path], capsys: pytest.CaptureFixture[str]
) -> None:
    root = graftkit_root(BASE)
    for args, message in [
        (("update", "--to", "v1"), "--to needs a source"),
        (("update",), "pins no sources"),
        (("update", "shared"), "no shared source"),
        (("update", "acme"), "pins no vendor `acme`"),
    ]:
        assert cli.run(root, "skills", *args) == 1
        assert message in capsys.readouterr().err
    root = graftkit_root(BASE + SHARED)
    assert cli.run(root, "skills", "update", "acme") == 1
    assert "A bundled vendor moves with the content release" in capsys.readouterr().err


def test_vendors(
    cli: Cli, graftkit_root: Callable[[str], Path], capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.run(graftkit_root(BASE), "skills", "vendors") == 1
    assert "no allow-list" in capsys.readouterr().err
    root = graftkit_root(BASE + SHARED)
    assert cli.run(root, "skills", "vendors") == 0
    out = capsys.readouterr().out
    assert VENDOR_REPO in out
    assert "bundled" in out
    root = graftkit_root(BASE + SHARED + '\n[skills.sources.acme]\nversion = "v2"\n')
    assert cli.run(root, "skills", "vendors") == 0
    assert "pins v2" in capsys.readouterr().out


def test_invalid_edit_restores_the_file(
    cli: Cli,
    graftkit_root: Callable[[str], Path],
    fetcher: FakeGitHub,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = graftkit_root(BASE + SHARED)
    before = (root / "graftkit.toml").read_text()
    assert cli.run(root, "skills", "add", "shared", "Bad_Name") == 1
    assert "invalid names: Bad_Name" in capsys.readouterr().err
    assert (root / "graftkit.toml").read_text() == before

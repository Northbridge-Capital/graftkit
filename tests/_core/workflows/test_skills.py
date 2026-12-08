"""The ``skills`` commands: sources, sync, local skills, updates and the generated skill."""

from __future__ import annotations

import json
import tomllib
from collections.abc import Callable
from pathlib import Path

import pytest
import yaml

from graftkit._core.context import Context
from graftkit._core.skills.spec import check_skill
from graftkit.testing import FakeGit, FakeGitHub, Result, run

from builders import (
    CORE,
    GENERATED_SKILL_FILE,
    VENDOR_REPO,
    OfflineFetcher,
    command_extension,
    content_release,
    skills_root,
    standard,
)


def test_sync_generates_a_skill_of_the_root_commands(graftkit_root: Callable[[str], Path]) -> None:
    root = graftkit_root(skills_root("claude"))
    extension = command_extension("deploy")
    assert run(root, "skills", "sync", extension=extension).code == 0
    text = (root / GENERATED_SKILL_FILE).read_text()
    assert "| `graftkit deploy` | Deploy the bundle. | hand-off | no |" in text
    assert "| `graftkit skills sync` |" not in text
    assert "`graftkit deploy`" in text.split("Hand these to the user")[1].split(".")[0]
    assert not [f for f in check_skill(root / GENERATED_SKILL_FILE.parent) if f.level == "error"]
    lock = json.loads((root / "graftkit.lock").read_text())
    assert list(lock["generated"]) == ["graftkit"]
    assert (root / ".claude/skills/graftkit").is_symlink()
    assert run(root, "skills", "sync", "--check", extension=extension).code == 0
    status = run(root, "skills", "status", extension=extension).out
    assert "generated" in status


def test_check_notices_changed_commands_and_sync_rebuilds_offline(
    graftkit_root: Callable[[str], Path],
) -> None:
    root = graftkit_root(skills_root("claude"))
    assert run(root, "skills", "sync", extension=command_extension("deploy")).code == 0
    grown = command_extension("deploy", "build")
    check = run(root, "skills", "sync", "--check", extension=grown)
    assert check.code == 1
    assert "the generated `graftkit` skill is out of date" in check.err
    assert run(root, "skills", "sync", extension=grown).code == 0
    assert "`graftkit build`" in (root / GENERATED_SKILL_FILE).read_text()
    _ = (root / GENERATED_SKILL_FILE).write_text("edited by hand")
    assert run(root, "skills", "sync", extension=grown).code == 0
    assert "`graftkit build`" in (root / GENERATED_SKILL_FILE).read_text()


def test_a_local_skill_with_the_generated_name_is_refused(
    graftkit_root: Callable[[str], Path],
) -> None:
    root = graftkit_root(skills_root("claude"))
    (root / GENERATED_SKILL_FILE.parent).mkdir(parents=True)
    _ = (root / GENERATED_SKILL_FILE).write_text("---\nname: graftkit\ndescription: Mine.\n---\n")
    result = run(root, "skills", "sync")
    assert result.code == 1
    assert "A local skill is named `graftkit`" in result.err


def test_update_as_a_pull_request(graftkit_root: Callable[[str], Path]) -> None:
    github = standard()
    root = graftkit_root(
        skills_root("claude")
        + '\n[skills.sources.shared]\nversion = "v1.0.0"\n'
        + '[skills.sources.acme]\nversion = "v1"\nskills = ["beta"]\n'
    )
    assert run(root, "skills", "sync", github=github).code == 0
    git = FakeGit()
    result = run(root, "skills", "update", "acme", "--pr", github=github, git=git)
    assert result.code == 0, result.err
    [opened] = git.opened
    assert f"Opened {opened.url}" in result.err
    assert opened.target == str(root)
    assert opened.branch == "graftkit/skills-update-v2"
    assert "acme v1 -> v2" in opened.title
    assert 'version = "v2"' in (root / "graftkit.toml").read_text()


def _run(root: Path | None, *args: str) -> Result:
    """Run a command; these never need GitHub, and the fetcher fails the test if one asks."""
    return run(root, *args, github=OfflineFetcher())


def _new(root: Path, name: str, description: str = "Use when testing.") -> Result:
    return _run(root, "skills", "new", "--name", name, "--description", description, "--yes")


def test_new_creates_a_valid_linked_skill(graftkit_root: Callable[[str], Path]) -> None:
    root = graftkit_root(skills_root("claude", "codex"))
    assert _new(root, "add-scraper", "Use when: adding a scraper #domain.").code == 0
    text = (root / ".agents/skills/add-scraper/SKILL.md").read_text()
    frontmatter = yaml.safe_load(text.split("---")[1])
    assert frontmatter == {
        "name": "add-scraper",
        "description": "Use when: adding a scraper #domain.",
    }
    assert (root / ".claude/skills/add-scraper").is_symlink()
    result = _run(root, "skills", "sync", "--check")
    assert result.code == 0
    assert "2 skill(s) in step for every harness (1 local)" in result.err


def test_new_refuses_an_existing_or_invalid_name(graftkit_root: Callable[[str], Path]) -> None:
    root = graftkit_root(skills_root("claude", "codex"))
    assert _new(root, "a").code == 0
    again = _new(root, "a")
    assert again.code == 1
    assert "already exists" in again.err
    invalid = _new(root, "Bad")
    assert invalid.code == 1
    assert "Use 1-64 lowercase letters" in invalid.err


def test_status_sync_and_validate(graftkit_root: Callable[[str], Path]) -> None:
    root = graftkit_root(skills_root("claude", "codex"))
    result = _run(root, "skills", "status")
    assert result.code == 0
    assert "No skills" in result.err
    (root / ".agents/skills/bad").mkdir(parents=True)
    _ = (root / ".agents/skills/bad/SKILL.md").write_text("---\nname: wrong\n---\nx\n")
    (root / ".agents/skills/fine").mkdir()
    _ = (root / ".agents/skills/fine/SKILL.md").write_text(
        "---\nname: fine\ndescription: d\nextra: 1\n---\nx\n"
    )
    (root / ".claude/skills/stray").mkdir(parents=True)

    result = _run(root, "skills", "status")
    assert result.code == 0
    out = result
    assert "out of step" in out.out
    assert "2 error(s)" in out.out
    assert "1 warning(s)" in out.out
    assert "would create .claude/skills/bad" in out.err

    result = _run(root, "skills", "sync", "--check")
    assert result.code == 1
    assert "link change(s) pending" in result.err
    assert not (root / ".claude/skills/bad").exists()

    result = _run(root, "skills", "sync")
    assert result.code == 1
    err = result.err
    assert "linked .claude/skills/bad" in err
    assert "stray entry or entries" in err
    assert "2 skill error(s)" in err

    result = _run(root, "skills", "validate")
    assert result.code == 1
    assert "must match the folder name" in result.err
    (root / ".agents/skills/bad/SKILL.md").unlink()
    (root / ".agents/skills/bad").rmdir()
    assert _run(root, "skills", "validate").code == 0


def test_skills_need_a_root_and_a_table(graftkit_root: Callable[[str], Path]) -> None:
    result = _run(None, "skills", "status")
    assert result.code == 1
    assert "inside a repository" in result.err
    result = _run(graftkit_root(CORE), "skills", "status")
    assert result.code == 1
    assert "no [skills] table" in result.err


def test_new_describe_document(graftkit_root: Callable[[str], Path]) -> None:
    result = _run(graftkit_root(skills_root("claude", "codex")), "skills", "new", "--describe")
    assert result.code == 0
    document = json.loads(result.out)
    assert [question["key"] for question in document["questions"]] == ["name", "description"]


def test_duplicate_harness_is_rejected(graftkit_root: Callable[[str], Path]) -> None:
    context = Context.load(graftkit_root(CORE + '[skills]\nharnesses = ["pi", "pi"]\n'))
    assert "list each harness once" in context.problems[0]


@pytest.mark.parametrize("description", ["true", "null", "123", "no"])
def test_new_keeps_a_description_yaml_would_read_as_another_type(
    graftkit_root: Callable[[str], Path], description: str
) -> None:
    root = graftkit_root(skills_root("claude", "codex"))
    assert _new(root, "plain", description).code == 0
    text = (root / ".agents/skills/plain/SKILL.md").read_text()
    assert yaml.safe_load(text.split("---")[1])["description"] == description
    assert _run(root, "skills", "validate").code == 0


BASE = CORE + '\n[skills]\nharnesses = ["claude", "codex"]  # keep this comment\n'


SHARED = '\n[skills.sources.shared]\nversion = "v1.0.0"\nbundles = ["common"]\n'


class Cli:
    """Runs commands against the test's fake GitHub, which a test can swap."""

    def __init__(self, github: FakeGitHub) -> None:
        self.github = github

    def run(self, root: Path, *args: str) -> Result:
        return run(root, *args, github=self.github)


@pytest.fixture
def fetcher() -> FakeGitHub:
    return standard()


@pytest.fixture
def cli(fetcher: FakeGitHub) -> Cli:
    return Cli(fetcher)


def _sources(root: Path) -> dict[str, object]:
    sources: dict[str, object] = tomllib.loads((root / "graftkit.toml").read_text())["skills"].get(
        "sources", {}
    )
    return sources


def _installed(root: Path) -> list[str]:
    return sorted(p.name for p in (root / ".agents/skills").iterdir())


def test_sync_installs_locks_links_and_then_checks_offline(
    cli: Cli,
    graftkit_root: Callable[[str], Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = graftkit_root(BASE + SHARED)
    result = cli.run(root, "skills", "sync")
    assert result.code == 0
    assert _installed(root) == ["alpha", "git-commit", "graftkit"]
    assert (root / ".claude/skills/alpha").is_symlink()
    lock = json.loads((root / "graftkit.lock").read_text())
    assert lock["sources"]["acme"]["pinned_by"] == "shared@v1.0.0"
    assert "installed alpha (acme)" in result.err

    cli.github = OfflineFetcher()
    assert cli.run(root, "skills", "sync", "--check").code == 0
    assert cli.run(root, "skills", "sync").code == 0
    result = cli.run(root, "skills", "status")
    assert result.code == 0
    out = result.out
    assert "acme" in out
    assert "v1.0.0" in out


def test_a_vendors_top_level_licence_is_not_copied(
    cli: Cli, graftkit_root: Callable[[str], Path]
) -> None:
    root = graftkit_root(BASE + SHARED)
    assert cli.run(root, "skills", "sync").code == 0
    assert "alpha" in _installed(root)
    assert not (root / ".agents/licenses").exists()
    assert not any(path.name == "LICENSE" for path in (root / ".agents").rglob("*"))


def test_drift_is_caught_and_only_force_replaces_edits(
    cli: Cli,
    graftkit_root: Callable[[str], Path],
    fetcher: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = graftkit_root(BASE + SHARED)
    assert cli.run(root, "skills", "sync").code == 0
    skill = root / ".agents/skills/alpha/SKILL.md"
    _ = skill.write_text("edited")
    cli.github = OfflineFetcher()
    result = cli.run(root, "skills", "sync", "--check")
    assert result.code == 1
    assert "alpha (acme) is modified" in result.err
    result = cli.run(root, "skills", "status")
    assert result.code == 0
    assert "modified" in result.out

    cli.github = fetcher
    result = cli.run(root, "skills", "sync")
    assert result.code == 1
    assert "edited by hand: alpha" in result.err
    assert skill.read_text() == "edited"
    assert cli.run(root, "skills", "sync", "--force").code == 0
    assert skill.read_text() != "edited"

    (root / ".agents/skills/git-commit/SKILL.md").unlink()
    assert cli.run(root, "skills", "sync").code == 0
    assert (root / ".agents/skills/git-commit/SKILL.md").is_file()


def test_stale_lock_fails_check(
    cli: Cli,
    graftkit_root: Callable[[str], Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = graftkit_root(BASE + SHARED)
    cli.github = OfflineFetcher()
    result = cli.run(root, "skills", "sync", "--check")
    assert result.code == 1
    assert "out of date" in result.err
    result = cli.run(root, "skills", "status")
    assert result.code == 0
    assert "out of date" in result.err


def test_local_skill_with_a_source_name_is_never_overwritten(
    cli: Cli, graftkit_root: Callable[[str], Path]
) -> None:
    root = graftkit_root(BASE + SHARED)
    (root / ".agents/skills/alpha").mkdir(parents=True)
    _ = (root / ".agents/skills/alpha/SKILL.md").write_text("mine")
    result = cli.run(root, "skills", "sync")
    assert result.code == 1
    assert "Local skills have the names of source skills: `alpha` (acme)" in result.err
    assert (root / ".agents/skills/alpha/SKILL.md").read_text() == "mine"
    assert not (root / "graftkit.lock").exists()


def test_add_remove_and_local_skills_survive(
    cli: Cli, graftkit_root: Callable[[str], Path]
) -> None:
    root = graftkit_root(BASE)
    assert (
        cli.run(root, "skills", "new", "--name", "mine", "--description", "Mine.", "--yes").code
        == 0
    )
    assert cli.run(root, "skills", "add", "shared", "--bundle", "common").code == 0
    assert _sources(root) == {"shared": {"version": "v1.0.0", "bundles": ["common"]}}
    assert "# keep this comment" in (root / "graftkit.toml").read_text()
    assert _installed(root) == ["alpha", "git-commit", "graftkit", "mine"]

    assert cli.run(root, "skills", "add", "acme", "beta").code == 0
    assert _sources(root)["acme"] == {"version": "v1", "skills": ["beta"]}
    assert _installed(root) == ["alpha", "beta", "git-commit", "graftkit", "mine"]

    assert cli.run(root, "skills", "remove", "acme", "alpha").code == 0
    shared = _sources(root)["shared"]
    assert isinstance(shared, dict)
    assert shared["exclude"] == ["acme/alpha"]
    assert _installed(root) == ["beta", "git-commit", "graftkit", "mine"]

    assert cli.run(root, "skills", "add", "acme", "alpha").code == 0
    shared = _sources(root)["shared"]
    assert isinstance(shared, dict)
    assert "exclude" not in shared

    assert cli.run(root, "skills", "add", "acme", "--all").code == 0
    assert _sources(root)["acme"] == {"version": "v1", "skills": ["*"]}
    assert cli.run(root, "skills", "remove", "acme", "gamma").code == 0
    assert _sources(root)["acme"] == {"version": "v1", "skills": ["*"], "exclude": ["gamma"]}
    assert cli.run(root, "skills", "add", "acme", "gamma").code == 0
    assert _sources(root)["acme"] == {"version": "v1", "skills": ["*"]}

    result = cli.run(root, "skills", "remove", "shared")
    assert result.code == 1
    assert "Remove the vendor sources first" in result.err
    assert cli.run(root, "skills", "remove", "acme").code == 0
    assert cli.run(root, "skills", "remove", "shared", "git-commit", "--bundle", "common").code == 0
    assert cli.run(root, "skills", "remove", "shared").code == 0
    assert _installed(root) == ["graftkit", "mine"]
    lock = json.loads((root / "graftkit.lock").read_text())
    assert (lock["sources"], list(lock["generated"])) == ({}, ["graftkit"])


def test_add_and_remove_errors(cli: Cli, graftkit_root: Callable[[str], Path]) -> None:
    root = graftkit_root(BASE)
    result = cli.run(root, "skills", "add", "acme", "alpha")
    assert result.code == 1
    assert "add `shared` first" in result.err
    for args, message in [
        (("add", "shared"), "Name skills or --bundle"),
        (("add", "shared", "--all"), "--all is for vendors"),
        (("remove", "acme"), "no source `acme`"),
    ]:
        result = cli.run(root, "skills", *args)
        assert result.code == 1
        assert message in result.err
    assert cli.run(root, "skills", "add", "shared", "--bundle", "common").code == 0
    for args, message in [
        (("add", "acme"), "Name skills, or --all"),
        (("add", "acme", "x", "--bundle", "b"), "--bundle is for `shared`"),
        (("add", "other", "x"), "not on the allow-list"),
        (("remove", "acme", "--bundle", "b"), "--bundle is for `shared`"),
        (("remove", "shared", "--bundle", "nope"), "does not use bundles: nope"),
        (("add", "shared", "--bundle", "nope"), "no bundle `nope`"),
    ]:
        result = cli.run(root, "skills", *args)
        assert result.code == 1, args
        assert message in result.err
    assert _sources(root) == {"shared": {"version": "v1.0.0", "bundles": ["common"]}}


def test_update_moves_pins_and_syncs(
    cli: Cli,
    graftkit_root: Callable[[str], Path],
    fetcher: FakeGitHub,
) -> None:
    root = graftkit_root(
        BASE + SHARED + '\n[skills.sources.acme]\nversion = "v1"\nskills = ["beta"]\n'
    )
    assert cli.run(root, "skills", "sync").code == 0
    result = cli.run(root, "skills", "update")
    assert result.code == 0
    assert "acme: v1 -> v2" in result.err
    assert _sources(root)["acme"] == {"version": "v2", "skills": ["beta"]}
    lock = json.loads((root / "graftkit.lock").read_text())
    assert lock["sources"]["acme"]["overrides"] == "v1"
    result = cli.run(root, "skills", "status")
    assert result.code == 0
    assert "over the reviewed v1" in result.err

    _ = content_release(fetcher, "v1.1.0")
    assert cli.run(root, "skills", "update", "shared").code == 0
    shared = _sources(root)["shared"]
    assert isinstance(shared, dict)
    assert shared["version"] == "v1.1.0"
    assert cli.run(root, "skills", "update", "acme", "--to", "v1").code == 0
    assert _sources(root)["acme"] == {"version": "v1", "skills": ["beta"]}
    result = cli.run(root, "skills", "update", "shared")
    assert result.code == 0
    assert "already at its latest" in result.err


def test_update_errors(cli: Cli, graftkit_root: Callable[[str], Path]) -> None:
    root = graftkit_root(BASE)
    for args, message in [
        (("update", "--to", "v1"), "--to needs a source"),
        (("update",), "pins no sources"),
        (("update", "shared"), "no shared source"),
        (("update", "acme"), "pins no vendor `acme`"),
    ]:
        result = cli.run(root, "skills", *args)
        assert result.code == 1
        assert message in result.err
    root = graftkit_root(BASE + SHARED)
    result = cli.run(root, "skills", "update", "acme")
    assert result.code == 1
    assert "A bundled vendor moves with the content release" in result.err


def test_vendors(cli: Cli, graftkit_root: Callable[[str], Path]) -> None:
    result = cli.run(graftkit_root(BASE), "skills", "vendors")
    assert result.code == 1
    assert "no allow-list" in result.err
    root = graftkit_root(BASE + SHARED)
    result = cli.run(root, "skills", "vendors")
    assert result.code == 0
    out = result.out
    assert VENDOR_REPO in out
    assert "bundled" in out
    root = graftkit_root(BASE + SHARED + '\n[skills.sources.acme]\nversion = "v2"\n')
    result = cli.run(root, "skills", "vendors")
    assert result.code == 0
    assert "pins v2" in result.out


def test_invalid_edit_restores_the_file(
    cli: Cli,
    graftkit_root: Callable[[str], Path],
    fetcher: FakeGitHub,
) -> None:
    root = graftkit_root(BASE + SHARED)
    before = (root / "graftkit.toml").read_text()
    result = cli.run(root, "skills", "add", "shared", "Bad_Name")
    assert result.code == 1
    assert "invalid names: Bad_Name" in result.err
    assert (root / "graftkit.toml").read_text() == before

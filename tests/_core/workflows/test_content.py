"""The content repository: ``skills review`` and ``skills promote``."""

from __future__ import annotations

import json
import tomllib
from collections.abc import Callable
from pathlib import Path

import pytest

from graftkit.testing import FakeGitHub, run

from builders import (
    CORE,
    VENDOR_REPO,
    FakePublisher,
    manifest,
    skill_hash,
    skill_md,
    skills_root,
    standard,
)


def test_the_generated_skill_is_not_promoted(graftkit_root: Callable[[str], Path]) -> None:
    root = graftkit_root(
        skills_root("claude") + '\n[settings]\ncontent_repository = "acme/skills"\n'
    )
    assert run(root, "skills", "sync").code == 0
    result = run(root, "skills", "promote", "graftkit")
    assert result.code == 1
    assert "comes from `generated`" in result.err


def _content_repo(folder: Path, bundles: str, vendors: str) -> Path:
    folder.mkdir(parents=True)
    _ = (folder / "graftkit.toml").write_text(CORE)
    _ = (folder / "graftkit-content.toml").write_bytes(manifest())
    _ = (folder / "bundles.toml").write_text(bundles)
    _ = (folder / "vendors.toml").write_text(vendors)
    (folder / "skills" / "git-commit").mkdir(parents=True)
    _ = (folder / "skills" / "git-commit" / "SKILL.md").write_bytes(skill_md("git-commit"))
    return folder


VENDORS = f'[vendors.acme]\nrepository = "{VENDOR_REPO}"\nversion = "v1"\n'


BUNDLES = '[bundles.common]\nskills = ["git-commit", "acme/alpha"]\n'


def test_review_pins_bundled_vendor_skills(tmp_path: Path) -> None:
    github = standard()
    content = _content_repo(tmp_path / "content", BUNDLES, VENDORS)
    result = run(content, "skills", "review", "--check", github=github)
    assert result.code == 1
    assert "vendors.lock is out of date" in result.err
    result = run(content, "skills", "review", github=github)
    assert result.code == 0, result.err
    assert "acme v1" in result.err
    lock = json.loads((content / "vendors.lock").read_text())
    release = github.commits[github.tags[VENDOR_REPO]["v1"]]
    assert lock["vendors"]["acme"]["skills"] == {"alpha": skill_hash(release, "alpha")}
    assert run(content, "skills", "review", "--check", github=github).code == 0


@pytest.mark.parametrize(
    ("bundles", "message"),
    [
        ('[bundles.x]\nskills = ["acme/nope"]\n', "has no skill nope"),
        ('[bundles.x]\nskills = ["other/a"]\n', "`other` is not allow-listed"),
        ('[bundles.x]\nskills = ["missing"]\n', "no shared skill `missing`"),
        ("[bundles.x]\nskills = 3\n", "is not a valid content release"),
        ("[bundles\n", "not valid TOML"),
    ],
)
def test_review_errors(tmp_path: Path, bundles: str, message: str) -> None:
    content = _content_repo(tmp_path / "content", bundles, VENDORS)
    result = run(content, "skills", "review", github=standard())
    assert result.code == 1
    assert message in result.err


def test_review_needs_a_content_repository(graftkit_root: Callable[[str], Path]) -> None:
    assert "run this in the content repository" in run(graftkit_root(CORE), "skills", "review").err
    assert "Run this in the content repository" in run(None, "skills", "review").err


def test_review_reports_shared_skill_errors(tmp_path: Path) -> None:
    content = _content_repo(tmp_path / "content", '[bundles.x]\nskills = ["git-commit"]\n', "")
    _ = (content / "skills" / "git-commit" / "SKILL.md").write_text("---\nname: wrong\n---\nx\n")
    result = run(content, "skills", "review", github=FakeGitHub())
    assert result.code == 1
    assert "shared skill error(s)" in result.err


def test_promote_a_local_skill(tmp_path: Path, graftkit_root: Callable[[str], Path]) -> None:
    github = standard()
    content = _content_repo(tmp_path / "content", BUNDLES, VENDORS)
    assert run(content, "skills", "review", github=github).code == 0
    root = graftkit_root(skills_root("claude"))
    assert (
        run(root, "skills", "new", "--name", "add-scraper", "--description", "D.", "--yes").code
        == 0
    )
    publisher = FakePublisher(content)
    result = run(
        root,
        "skills",
        "promote",
        "add-scraper",
        "--bundle",
        "data",
        publisher=publisher,
        github=github,
    )
    assert result.code == 0, result.err
    assert publisher.opened == [
        ("example/agent-skills", "promote/add-scraper", "Add the shared skill add-scraper")
    ]
    assert (content / "skills" / "add-scraper" / "SKILL.md").is_file()
    assert tomllib.loads((content / "bundles.toml").read_text())["bundles"]["data"] == {
        "skills": ["add-scraper"]
    }
    again = run(root, "skills", "promote", "add-scraper", publisher=publisher, github=github)
    assert again.code == 1
    assert "already has a shared skill" in again.err


def test_promote_a_vendor_skill(tmp_path: Path, graftkit_root: Callable[[str], Path]) -> None:
    github = standard()
    vendors = f'[vendors.acme]\nrepository = "{VENDOR_REPO}"\n'
    content = _content_repo(
        tmp_path / "content", '[bundles.common]\nskills = ["git-commit"]\n', vendors
    )
    root = graftkit_root(skills_root("claude"))
    publisher = FakePublisher(content)
    result = run(
        root,
        "skills",
        "promote",
        "acme/beta",
        "--bundle",
        "common",
        publisher=publisher,
        github=github,
    )
    assert result.code == 0, result.err
    assert 'version = "v2"' in (content / "vendors.toml").read_text()
    assert "through the `common` bundle." in publisher.bodies[-1]
    assert "skills add" not in publisher.bodies[-1]
    lock = json.loads((content / "vendors.lock").read_text())
    assert set(lock["vendors"]["acme"]["skills"]) == {"beta"}
    for args, message in [
        (("acme/beta",), "name one with --bundle"),
        (("other/x", "--bundle", "common"), "not on the allow-list"),
        (("acme/beta", "--bundle", "common"), "already has `acme/beta`"),
        (("nope",), "has no skill `nope`"),
    ]:
        result = run(root, "skills", "promote", *args, publisher=publisher, github=github)
        assert result.code == 1, args
        assert message in result.err


def test_promote_refuses_managed_skills_and_outside_roots(
    graftkit_root: Callable[[str], Path],
) -> None:
    github = standard()
    root = graftkit_root(
        skills_root("claude")
        + '\n[skills.sources.shared]\nversion = "v1.0.0"\nbundles = ["common"]\n'
    )
    assert run(root, "skills", "sync", github=github).code == 0
    result = run(root, "skills", "promote", "alpha", publisher=FakePublisher(), github=github)
    assert result.code == 1
    assert "comes from `acme`" in result.err
    assert run(None, "skills", "promote", "x").code == 1


def test_a_promoted_local_copy_gives_way_to_the_shared_release(
    graftkit_root: Callable[[str], Path],
) -> None:
    github = standard()
    root = graftkit_root(skills_root("claude"))
    (root / ".agents/skills/git-commit").mkdir(parents=True)
    _ = (root / ".agents/skills/git-commit/SKILL.md").write_bytes(skill_md("git-commit"))
    result = run(root, "skills", "add", "shared", "git-commit", github=github)
    assert result.code == 0, result.err
    lock = json.loads((root / "graftkit.lock").read_text())
    assert "git-commit" in lock["sources"]["shared"]["skills"]


def test_review_rewrites_an_unreadable_vendors_lock(tmp_path: Path) -> None:
    github = standard()
    content = _content_repo(tmp_path / "content", BUNDLES, VENDORS)
    _ = (content / "vendors.lock").write_text("<<<<<<< HEAD\n{")
    result = run(content, "skills", "review", github=github)
    assert result.code == 0, result.err
    assert json.loads((content / "vendors.lock").read_text())["lock_version"] == 1


def test_a_vendors_lock_must_declare_its_format(tmp_path: Path) -> None:
    github = standard()
    content = _content_repo(tmp_path / "content", BUNDLES, VENDORS)
    assert run(content, "skills", "review", github=github).code == 0
    lock = json.loads((content / "vendors.lock").read_text())
    del lock["lock_version"]
    _ = (content / "vendors.lock").write_text(json.dumps(lock))
    result = run(content, "skills", "review", "--check", github=github)
    assert result.code == 1
    assert "lock_version" in result.err

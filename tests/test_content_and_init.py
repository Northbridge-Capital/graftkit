from __future__ import annotations

import json
import subprocess
import sys
import tomllib
from collections.abc import Callable
from pathlib import Path

import pytest
from cli_interview_kit import CliError

from graftkit import __version__
from graftkit.skills import publish
from graftkit.skills.publish import GhPublisher
from graftkit.testing import FakeGitHub, run

from fake_sources import VENDOR_REPO, skill_hash, skill_md, standard

CORE = '[cli]\ncore = "0.1.0"\n'


class FakePublisher:
    """Applies proposed changes to local folders and records the pull requests."""

    def __init__(self, content: Path | None = None) -> None:
        self.content = content
        self.opened: list[tuple[str, str, str]] = []
        self.bodies: list[str] = []

    def propose(
        self, repository: str, branch: str, title: str, body: str, change: Callable[[Path], None]
    ) -> str:
        assert self.content is not None
        change(self.content)
        self.opened.append((repository, branch, title))
        self.bodies.append(body)
        return f"https://github.com/{repository}/pull/{len(self.opened)}"

    def propose_here(
        self, root: Path, branch: str, title: str, body: str, apply: Callable[[], None]
    ) -> str:
        apply()
        self.opened.append((str(root), branch, title))
        self.bodies.append(body)
        return "https://github.com/acme/repo/pull/9"


def _content_repo(folder: Path, bundles: str, vendors: str) -> Path:
    folder.mkdir(parents=True)
    _ = (folder / "graftkit.toml").write_text(CORE)
    _ = (folder / "graftkit-content.toml").write_text('schema = 1\nrequires_core = ">=0.1"\n')
    _ = (folder / "bundles.toml").write_text(bundles)
    _ = (folder / "vendors.toml").write_text(vendors)
    (folder / "skills" / "git-commit").mkdir(parents=True)
    _ = (folder / "skills" / "git-commit" / "SKILL.md").write_bytes(skill_md("git-commit"))
    return folder


VENDORS = f'[vendors.acme]\nrepository = "{VENDOR_REPO}"\nversion = "v1"\n'
BUNDLES = '[bundles.common]\nskills = ["git-commit", "acme/alpha"]\n'


def test_init_writes_a_root_and_ci_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    result = run(None, "init", "--harnesses", "claude", "--content-repository", "a/skills", "--yes")
    assert result.code == 0, result.err
    config = tomllib.loads((tmp_path / "graftkit.toml").read_text())
    assert config["skills"] == {"harnesses": ["claude"]}
    assert config["settings"]["content_repository"] == "a/skills"
    assert config["cli"]["core"] == __version__
    workflow = (tmp_path / ".github/workflows/graftkit.yml").read_text()
    assert f'uvx --from "graftkit=={__version__}" graftkit skills sync --check' in workflow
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
    _ = (tmp_path / "graftkit.toml").unlink()
    (tmp_path / ".github/workflows").mkdir(parents=True)
    _ = (tmp_path / ".github/workflows/graftkit.yml").write_text("mine")
    result = run(None, "init", "--yes")
    assert result.code == 1
    assert "exist already" in result.err
    assert run(None, "init", "--content-repository", "not a repo", "--yes").code != 0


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
    ("bundles", "vendors", "message"),
    [
        ('[bundles.x]\nskills = ["acme/nope"]\n', VENDORS, "has no skill nope"),
        ('[bundles.x]\nskills = ["other/a"]\n', VENDORS, "`other` is not allow-listed"),
        ('[bundles.x]\nskills = ["missing"]\n', VENDORS, "no shared skill `missing`"),
        ("[bundles.x]\nskills = 3\n", VENDORS, "Invalid bundles.toml"),
        ("[bundles\n", VENDORS, "not valid TOML"),
    ],
)
def test_review_errors(tmp_path: Path, bundles: str, vendors: str, message: str) -> None:
    content = _content_repo(tmp_path / "content", bundles, vendors)
    result = run(content, "skills", "review", github=standard())
    assert result.code == 1
    assert message in result.err


def test_review_needs_a_content_repository(make_root: Callable[[str], Path]) -> None:
    assert "run this in the content repository" in run(make_root(CORE), "skills", "review").err
    assert "Run this in the content repository" in run(None, "skills", "review").err


def test_review_reports_shared_skill_errors(tmp_path: Path) -> None:
    content = _content_repo(tmp_path / "content", '[bundles.x]\nskills = ["git-commit"]\n', "")
    _ = (content / "skills" / "git-commit" / "SKILL.md").write_text("---\nname: wrong\n---\nx\n")
    result = run(content, "skills", "review", github=FakeGitHub())
    assert result.code == 1
    assert "shared skill error(s)" in result.err


SKILLS_ROOT = CORE + '\n[skills]\nharnesses = ["claude"]\n'


def test_promote_a_local_skill(tmp_path: Path, make_root: Callable[[str], Path]) -> None:
    github = standard()
    content = _content_repo(tmp_path / "content", BUNDLES, VENDORS)
    assert run(content, "skills", "review", github=github).code == 0
    root = make_root(SKILLS_ROOT)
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


def test_promote_a_vendor_skill(tmp_path: Path, make_root: Callable[[str], Path]) -> None:
    github = standard()
    vendors = f'[vendors.acme]\nrepository = "{VENDOR_REPO}"\n'
    content = _content_repo(
        tmp_path / "content", '[bundles.common]\nskills = ["git-commit"]\n', vendors
    )
    root = make_root(SKILLS_ROOT)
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
    make_root: Callable[[str], Path],
) -> None:
    github = standard()
    root = make_root(
        SKILLS_ROOT + '\n[skills.sources.shared]\nversion = "v1.0.0"\nbundles = ["common"]\n'
    )
    assert run(root, "skills", "sync", github=github).code == 0
    result = run(root, "skills", "promote", "alpha", publisher=FakePublisher(), github=github)
    assert result.code == 1
    assert "comes from `acme`" in result.err
    assert run(None, "skills", "promote", "x").code == 1


def test_a_promoted_local_copy_gives_way_to_the_shared_release(
    make_root: Callable[[str], Path],
) -> None:
    github = standard()
    root = make_root(SKILLS_ROOT)
    (root / ".agents/skills/git-commit").mkdir(parents=True)
    _ = (root / ".agents/skills/git-commit/SKILL.md").write_bytes(skill_md("git-commit"))
    result = run(root, "skills", "add", "shared", "git-commit", github=github)
    assert result.code == 0, result.err
    lock = json.loads((root / "graftkit.lock").read_text())
    assert "git-commit" in lock["sources"]["shared"]["skills"]


def test_update_as_a_pull_request(make_root: Callable[[str], Path]) -> None:
    github = standard()
    root = make_root(
        SKILLS_ROOT
        + '\n[skills.sources.shared]\nversion = "v1.0.0"\n'
        + '[skills.sources.acme]\nversion = "v1"\nskills = ["beta"]\n'
    )
    assert run(root, "skills", "sync", github=github).code == 0
    publisher = FakePublisher()
    result = run(root, "skills", "update", "acme", "--pr", github=github, publisher=publisher)
    assert result.code == 0, result.err
    assert "Opened https://github.com/acme/repo/pull/9" in result.err
    [(_, branch, title)] = publisher.opened
    assert branch == "graftkit/skills-update-v2"
    assert "acme v1 -> v2" in title
    assert 'version = "v2"' in (root / "graftkit.toml").read_text()


GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com"]


def _git(*args: str, cwd: Path) -> str:
    command = [*GIT, *args]
    return subprocess.run(command, cwd=cwd, check=True, capture_output=True, text=True).stdout  # noqa: S603


@pytest.mark.skipif(sys.platform == "win32", reason="the fake gh is a shell script")
def test_gh_publisher_with_real_git(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    remote = tmp_path / "remote.git"
    _ = _git("init", "--bare", "-b", "main", str(remote), cwd=tmp_path)
    work = tmp_path / "work"
    _ = _git("clone", str(remote), str(work), cwd=tmp_path)
    _ = (work / "README.md").write_text("x")
    _ = _git("add", "-A", cwd=work)
    _ = _git("commit", "-m", "init", cwd=work)
    _ = _git("push", "origin", "HEAD:main", cwd=work)
    gh = tmp_path / "gh"
    _ = gh.write_text(
        "#!/bin/sh\n"
        f'if [ "$1 $2" = "repo clone" ]; then exec git clone "{remote}" "$4"; fi\n'
        'echo "https://github.com/acme/repo/pull/7"\n'
    )
    gh.chmod(0o755)
    real = publish.shutil.which
    monkeypatch.setattr(
        publish.shutil, "which", lambda name: str(gh) if name == "gh" else real(name)
    )
    monkeypatch.setenv("GIT_AUTHOR_NAME", "t")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "t@example.com")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "t")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "t@example.com")

    def change(clone: Path) -> None:
        _ = (clone / "new.md").write_text("new")

    url = GhPublisher().propose("acme/repo", "promote/x", "Add x", "body", change)
    assert url == "https://github.com/acme/repo/pull/7"
    assert "promote/x" in _git("ls-remote", "--heads", str(remote), cwd=tmp_path)

    def apply() -> None:
        _ = (work / "README.md").write_text("changed")

    url = GhPublisher().propose_here(work, "update/y", "Update", "body", apply)
    assert url.endswith("/pull/7")
    assert "update/y" in _git("ls-remote", "--heads", str(remote), cwd=tmp_path)
    _ = (work / "README.md").write_text("dirty")
    with pytest.raises(CliError, match="uncommitted changes"):
        _ = GhPublisher().propose_here(work, "update/z", "Update", "body", apply)
    monkeypatch.setattr(publish.shutil, "which", lambda name: None)
    with pytest.raises(CliError, match="not on the PATH"):
        _ = GhPublisher().propose("acme/repo", "b", "t", "body", change)
    monkeypatch.setattr(publish.shutil, "which", real)
    with pytest.raises(CliError, match="`git status` failed"):
        _ = GhPublisher().propose_here(tmp_path, "b", "t", "body", apply)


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


@pytest.mark.skipif(sys.platform == "win32", reason="the fake gh is a shell script")
def test_a_failed_update_pr_leaves_the_checkout_as_it_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    remote = tmp_path / "remote.git"
    _ = _git("init", "--bare", "-b", "main", str(remote), cwd=tmp_path)
    work = tmp_path / "work"
    _ = _git("clone", str(remote), str(work), cwd=tmp_path)
    _ = (work / ".gitignore").write_text(".claude/\n")
    _ = (work / "README.md").write_text("x")
    _ = _git("add", "-A", cwd=work)
    _ = _git("commit", "-m", "init", cwd=work)
    _ = _git("push", "origin", "HEAD:main", cwd=work)
    for name, value in (("NAME", "t"), ("EMAIL", "t@example.com")):
        monkeypatch.setenv(f"GIT_AUTHOR_{name}", value)
        monkeypatch.setenv(f"GIT_COMMITTER_{name}", value)

    def broken() -> None:
        _ = (work / "README.md").write_text("half done")
        _ = (work / "new.md").write_text("new")
        raise CliError("resolution failed")

    with pytest.raises(CliError, match="resolution failed"):
        _ = GhPublisher().propose_here(work, "update/x", "t", "b", broken)
    assert _git("rev-parse", "--abbrev-ref", "HEAD", cwd=work).strip() == "main"
    assert _git("status", "--porcelain", cwd=work) == ""
    assert "update/x" not in _git("branch", cwd=work)

    gh = tmp_path / "gh"
    _ = gh.write_text('#!/bin/sh\necho "https://github.com/acme/repo/pull/8"\n')
    gh.chmod(0o755)
    real = publish.shutil.which
    monkeypatch.setattr(publish.shutil, "which", lambda n: str(gh) if n == "gh" else real(n))

    def with_ignored_folder() -> None:
        (work / ".claude").mkdir()
        _ = (work / ".claude" / "x").write_text("ignored")
        _ = (work / "README.md").write_text("updated")

    url = GhPublisher().propose_here(work, "update/y", "t", "b", with_ignored_folder)
    assert url.endswith("/pull/8")


def test_git_or_gh_that_cannot_start(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(publish.shutil, "which", lambda n: "/no/such/binary")
    with pytest.raises(CliError, match="did not run"):
        _ = publish._run("git", "status")  # pyright: ignore[reportPrivateUsage]

"""``org``: the organisation's repositories, as the person can see them."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

from graftkit._core.skills.generate import generated_skill
from graftkit._core.workflows.describe import CommandEntry, Description
from graftkit.testing import FakeGitHub, run

from builders import git

SECTION = "- **Provides:** shared tools.\n- **Concepts:** bundles.\n- **Entry points:** `cli.py`."


@pytest.fixture
def github(monkeypatch: pytest.MonkeyPatch) -> FakeGitHub:
    monkeypatch.setenv("GRAFTKIT_ORGANISATION", "acme")
    fake = FakeGitHub()
    fake.add_repository("acme", "tools", description="Shared tools.", permission="WRITE")
    fake.add_repository("acme", "old", archived=True)
    return fake


def test_repos_lists_what_the_person_can_see(github: FakeGitHub) -> None:
    result = run(None, "org", "repos", github=github)
    assert result.code == 0, result.err
    assert "tools" in result.out
    assert "WRITE" in result.out
    assert "Shared tools." in result.out


def test_repos_as_json(github: FakeGitHub) -> None:
    published = github.publish("acme/tools", "v1", {"README.md": b"x"})
    document = json.loads(run(None, "org", "repos", "--json", github=github).out)
    assert [entry["name"] for entry in document] == ["old", "tools"]
    assert document[0]["archived"] is True
    assert document[1] == {
        "name": "tools",
        "description": "Shared tools.",
        "topics": [],
        "permission": "WRITE",
        "archived": False,
        "branch": "main",
        "commit": published,
    }


def test_repos_needs_the_organisation_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GRAFTKIT_ORGANISATION", raising=False)
    result = run(None, "org", "repos", github=FakeGitHub())
    assert result.code == 1
    assert "The setting `organisation` is not set" in result.err
    assert "GRAFTKIT_ORGANISATION" in result.err


def test_repos_reports_an_organisation_it_cannot_see(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GRAFTKIT_ORGANISATION", "nobody")
    result = run(None, "org", "repos", github=FakeGitHub())
    assert result.code == 1
    assert "No organisation `nobody` is visible" in result.err


def test_an_invalid_organisation_setting_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GRAFTKIT_ORGANISATION", "not an org/")
    result = run(None, "org", "repos", github=FakeGitHub())
    assert result.code == 1
    assert "Invalid settings in the environment: organisation" in result.err


def _published_root(github: FakeGitHub) -> str:
    deploy = CommandEntry(
        command="graftkit deploy",
        origin="tools",
        help="Deploy the bundle.",
        agent="hand-off",
        options=(),
        interview=None,
    )
    skill = generated_skill(Description(root=None, extension=None, problems=(), commands=(deploy,)))
    return github.publish(
        "acme/tools",
        "v1",
        {
            "README.md": f"# tools\n\n## For agents\n\n{SECTION}\n\n## Install\n".encode(),
            ".agents/skills/graftkit/SKILL.md": skill["SKILL.md"],
        },
    )


def test_map_reads_each_repository_s_readme_and_generated_skill(github: FakeGitHub) -> None:
    github.add_repository("acme", "site", permission="READ")
    published = _published_root(github)
    result = run(None, "org", "map", "--json", github=github)
    assert result.code == 0, result.err
    document = json.loads(result.out)
    assert document["organisation"] == "acme"
    assert [entry["name"] for entry in document["repositories"]] == ["site", "tools"]
    site, tools = document["repositories"]
    assert (site["commit"], site["for_agents"], site["commands"]) == (None, None, [])
    assert tools["commit"] == published
    assert tools["for_agents"] == SECTION
    assert tools["commands"] == [
        {
            "command": "graftkit deploy",
            "help": "Deploy the bundle.",
            "agent": "hand-off",
            "asks_questions": False,
        }
    ]


def test_map_for_people(github: FakeGitHub) -> None:
    _ = _published_root(github)
    result = run(None, "org", "map", github=github)
    assert result.code == 0, result.err
    assert "tools  WRITE  Shared tools." in result.out
    assert "- **Provides:** shared tools." in result.out
    assert "Commands: graftkit deploy" in result.out
    assert "old" not in result.out


def test_search_finds_text_in_the_repositories_the_person_can_read(github: FakeGitHub) -> None:
    _ = _published_root(github)
    github.add_repository("acme", "site")
    _ = github.publish("acme/site", "v1", {"deploy.sh": b"echo hi\n./deploy --all\n"})
    result = run(None, "org", "search", "Deploy", github=github)
    assert result.code == 0, result.err
    assert "site/deploy.sh" in result.out
    assert "./deploy --all" in result.out
    assert "tools/.agents/skills/graftkit/SKILL.md" in result.out
    narrowed = json.loads(
        run(None, "org", "search", "deploy", "--repo", "site", "--json", github=github).out
    )
    assert [(m["repository"], m["path"], m["fragments"]) for m in narrowed] == [
        ("site", "deploy.sh", ["./deploy --all"])
    ]
    capped = run(None, "org", "search", "deploy", "--limit", "1", "--json", github=github).out
    assert len(json.loads(capped)) == 1


def test_search_says_when_nothing_matched(github: FakeGitHub) -> None:
    result = run(None, "org", "search", "nowhere", github=github)
    assert result.code == 0, result.err
    assert "No file matched." in result.err


@pytest.mark.parametrize(
    ("option", "value", "message"),
    [
        ("--repo", "acme/tools", "`acme/tools` is not a repository name; give it without"),
        ("--limit", "0", "`0` is not a whole number above zero"),
        ("--limit", "many", "`many` is not a whole number above zero"),
    ],
)
def test_search_refuses_an_invalid_option(
    github: FakeGitHub, option: str, value: str, message: str
) -> None:
    result = run(None, "org", "search", "x", option, value, github=github)
    assert result.code == 2
    assert message in result.err


unix_only = pytest.mark.skipif(sys.platform == "win32", reason="the fake gh is a shell script")


class Remotes:
    """A bare remote per repository, a fake ``gh`` that clones them, and a folder for clones."""

    def __init__(self, folder: Path, github: FakeGitHub, monkeypatch: pytest.MonkeyPatch) -> None:
        self.folder = folder
        self.github = github
        self.work = folder / "work"
        gh = folder / "gh"
        # ``gh repo clone acme/NAME DIR -- FLAGS`` clones the local NAME.git, as from GitHub.
        _ = gh.write_text(
            "#!/bin/sh\n"
            'name="${3#*/}"; target="$4"; shift 5\n'
            f'git clone -q "$@" "{folder}/$name.git" "$target" || exit 1\n'
            'url="https://github.com/acme/$name.git"\n'
            'git -C "$target" remote set-url origin "$url"\n'
            f'exec git -C "$target" config "url.{folder}/$name.git.insteadOf" "$url"\n'
        )
        gh.chmod(0o755)
        real = shutil.which
        monkeypatch.setattr(shutil, "which", lambda n: str(gh) if n == "gh" else real(n))
        for name, value in (("NAME", "t"), ("EMAIL", "t@example.com")):
            monkeypatch.setenv(f"GIT_AUTHOR_{name}", value)
            monkeypatch.setenv(f"GIT_COMMITTER_{name}", value)

    def add(self, name: str) -> None:
        """Create a repository with one commit, on GitHub and in the fake."""
        self.github.add_repository("acme", name)
        _ = self.github.publish(f"acme/{name}", "v1", {"README.md": b"x"})
        _ = git("init", "-q", "--bare", "-b", "main", f"{name}.git", cwd=self.folder)
        self.commit(name, "first")

    def commit(self, name: str, text: str) -> None:
        """Push a commit to a repository's remote from a scratch clone."""
        scratch = self.folder / "scratch"
        shutil.rmtree(scratch, ignore_errors=True)
        _ = git("clone", "-q", str(self.folder / f"{name}.git"), str(scratch), cwd=self.folder)
        _ = (scratch / "file.txt").write_text(text)
        _ = git("add", "-A", cwd=scratch)
        _ = git("commit", "-q", "-m", text, cwd=scratch)
        _ = git("push", "-q", "origin", "HEAD:main", cwd=scratch)

    def org(self, *args: str) -> str:
        """Run an org command on the clones folder and return what it reported."""
        result = run(None, "org", *args, "--into", str(self.work), github=self.github)
        assert result.code == 0, result.err
        return result.out + result.err


@pytest.fixture
def remotes(github: FakeGitHub, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Remotes:
    made = Remotes(tmp_path, github, monkeypatch)
    for name in ("tools", "site"):
        made.add(name)
    return made


@unix_only
def test_clone_adds_what_is_missing_with_the_identity(
    remotes: Remotes, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GRAFTKIT_GIT_NAME", "Ada Bot")
    monkeypatch.setenv("GRAFTKIT_GIT_EMAIL", "ada@example.com")
    report = remotes.org("clone")
    assert "Cloned site" in report
    assert "Cloned tools" in report
    assert sorted(path.name for path in remotes.work.iterdir()) == ["site", "tools"]
    clone = remotes.work / "tools"
    assert git("config", "--local", "user.name", cwd=clone).strip() == "Ada Bot"
    assert git("config", "--local", "user.email", cwd=clone).strip() == "ada@example.com"
    assert "Already in" in remotes.org("clone")


@unix_only
def test_clone_keeps_git_s_identity_when_none_is_set(remotes: Remotes) -> None:
    _ = remotes.org("clone")
    local = git("config", "--local", "--list", cwd=remotes.work / "tools")
    assert "user.name" not in local
    assert "user.email" not in local


@unix_only
def test_sync_fast_forwards_clean_clones_and_says_why_it_skipped_others(
    remotes: Remotes,
) -> None:
    _ = remotes.org("clone")
    remotes.add("new")
    remotes.github.add_repository("acme", "empty")
    (remotes.work / "empty").mkdir()
    _ = git("init", "-q", cwd=remotes.work / "empty")
    (remotes.work / "plain").mkdir()
    remotes.github.add_repository("acme", "plain")
    _ = remotes.github.publish("acme/plain", "v1", {"README.md": b"x"})
    remotes.commit("tools", "second")
    remotes.commit("site", "second")
    _ = (remotes.work / "site" / "draft.txt").write_text("work in progress")
    report = remotes.org("sync")
    assert "Updated tools" in report
    assert (remotes.work / "tools" / "file.txt").read_text() == "second"
    assert "Skipped site: local changes" in report
    assert "Skipped empty: the repository is empty on GitHub" in report
    assert "Skipped plain: not a git clone" in report
    assert "Not cloned: new" in report
    assert "Up to date: tools" in remotes.org("sync")


@unix_only
def test_sync_leaves_a_clone_of_another_repository_alone(remotes: Remotes) -> None:
    _ = remotes.org("clone")
    clone = remotes.work / "tools"
    _ = git("remote", "set-url", "origin", "https://github.com/other/tools.git", cwd=clone)
    _ = git("remote", "remove", "origin", cwd=remotes.work / "site")
    report = remotes.org("sync")
    assert "Skipped site: it has no origin" in report
    assert "Skipped tools: its origin is https://github.com/other/tools.git, not acme/tools" in (
        report
    )


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/acme/tools",
        "https://github.com/Acme/Tools.git",
        "git@github.com:acme/tools.git",
        "ssh://git@github.com/acme/tools",
    ],
)
@unix_only
def test_sync_accepts_every_form_of_the_origin_url(remotes: Remotes, url: str) -> None:
    _ = remotes.org("clone")
    clone = remotes.work / "tools"
    _ = git("remote", "set-url", "origin", url, cwd=clone)
    _ = git("config", f"url.{remotes.folder}/tools.git.insteadOf", url, cwd=clone)
    remotes.commit("tools", "second")
    assert "Updated tools" in remotes.org("sync")


@unix_only
def test_sync_leaves_a_clone_off_its_default_branch_alone(remotes: Remotes) -> None:
    _ = remotes.org("clone")
    clone = remotes.work / "tools"
    _ = git("switch", "-q", "-c", "feature", cwd=clone)
    remotes.commit("tools", "second")
    report = remotes.org("sync")
    assert "Skipped tools: not on main" in report
    assert (clone / "file.txt").read_text() != "second"


@unix_only
def test_sync_leaves_a_diverged_clone_alone(remotes: Remotes) -> None:
    _ = remotes.org("clone")
    clone = remotes.work / "tools"
    _ = (clone / "mine.txt").write_text("mine")
    _ = git("add", "-A", cwd=clone)
    _ = git("commit", "-q", "-m", "mine", cwd=clone)
    remotes.commit("tools", "theirs")
    report = remotes.org("sync")
    assert "Skipped tools: `git pull` failed:" in report
    assert (clone / "mine.txt").exists()


@unix_only
def test_a_failed_clone_stops_and_says_why(remotes: Remotes) -> None:
    shutil.rmtree(remotes.folder / "tools.git")
    result = run(None, "org", "clone", "--into", str(remotes.work), github=remotes.github)
    assert result.code == 1
    assert "`gh repo` failed:" in result.err
    assert not (remotes.work / "tools").exists()

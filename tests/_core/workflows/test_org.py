"""``org``: the organisation's repositories, as the person can see them."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from graftkit._core.skills.generate import generated_skill
from graftkit._core.workflows.describe import CommandEntry, Description
from graftkit.testing import FakeGit, FakeGitHub, Result, run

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


def test_repos_shows_no_access_when_github_does_not_say(github: FakeGitHub) -> None:
    github.add_repository("acme", "quiet", permission=None)
    document = json.loads(run(None, "org", "repos", "--json", github=github).out)
    assert [(entry["name"], entry["permission"]) for entry in document] == [
        ("old", "READ"),
        ("quiet", None),
        ("tools", "WRITE"),
    ]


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
    assert result.err.count("Invalid setting") == 1
    assert "organisation = `not an org/` in GRAFTKIT_ORGANISATION" in result.err
    assert "is not set" not in result.err


def _published_root(github: FakeGitHub) -> str:
    deploy = CommandEntry(
        command="graftkit deploy",
        origin="tools",
        help="Deploy the bundle.",
        agent="hand-off",
        asks_questions=False,
        describe={},
    )
    doctor = deploy.replaced(command="graftkit doctor", origin="core", help="Check.", agent="run")
    commands = (doctor, deploy)
    skill = generated_skill(
        Description(root=None, extension=None, problems=(), commands=commands), None
    )
    return github.publish(
        "acme/tools",
        "v1",
        {
            "README.md": f"# tools\n\n## For agents\n\n{SECTION}\n\n## Install\n".encode(),
            ".agents/skills/graftkit/SKILL.md": skill["SKILL.md"],
        },
    )


def test_map_reads_each_repository_s_readme_and_its_own_commands(github: FakeGitHub) -> None:
    github.add_repository("acme", "site", permission="READ")
    published = _published_root(github)
    result = run(None, "org", "map", "--json", github=github)
    assert result.code == 0, result.err
    document = json.loads(result.out)
    assert document["organisation"] == "acme"
    assert [entry["repository"]["name"] for entry in document["repositories"]] == ["site", "tools"]
    site, tools = document["repositories"]
    assert (site["repository"]["commit"], site["for_agents"], site["commands"]) == (None, None, [])
    assert tools["repository"]["commit"] == published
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
    assert "Commands: graftkit deploy\n" in result.out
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


class Clones:
    """A folder for clones, and the fakes ``org clone`` and ``org sync`` work through."""

    def __init__(self, folder: Path, github: FakeGitHub) -> None:
        self.github = github
        self.git = FakeGit()
        self.work = folder / "work"
        for name in ("tools", "site"):
            self.add(name)

    def add(self, name: str) -> None:
        """Add a repository with one commit to the organisation."""
        self.github.add_repository("acme", name)
        _ = self.github.publish(f"acme/{name}", "v1", {"README.md": b"x"})

    def change(self, name: str, **state: object) -> None:
        """Change the state of the clone of a repository."""
        folder = (self.work / name).absolute()
        self.git.clones[folder] = self.git.clones[folder].model_copy(update=state)

    def run(self, *args: str) -> Result:
        """Run an org command on the clones folder."""
        return run(None, "org", *args, "--into", str(self.work), github=self.github, git=self.git)

    def org(self, *args: str) -> str:
        """Run an org command on the clones folder and return what it reported."""
        result = self.run(*args)
        assert result.code == 0, result.err
        return result.out + result.err


@pytest.fixture
def clones(github: FakeGitHub, tmp_path: Path) -> Clones:
    return Clones(tmp_path, github)


def test_clone_adds_what_is_missing_with_the_identity(
    clones: Clones, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GRAFTKIT_GIT_NAME", "Ada Bot")
    monkeypatch.setenv("GRAFTKIT_GIT_EMAIL", "ada@example.com")
    report = clones.org("clone")
    assert "Cloned site" in report
    assert "Cloned tools" in report
    assert sorted(path.name for path in clones.work.iterdir()) == ["site", "tools"]
    tools = clones.git.clones[(clones.work / "tools").absolute()]
    assert tools.repository == "acme/tools"
    assert tools.config == {"user.name": "Ada Bot", "user.email": "ada@example.com"}
    assert "Already in" in clones.org("clone")


def test_clone_keeps_git_s_identity_when_none_is_set(clones: Clones) -> None:
    _ = clones.org("clone")
    assert clones.git.clones[(clones.work / "tools").absolute()].config == {}


def test_sync_fast_forwards_clean_clones_and_says_why_it_skipped_others(
    clones: Clones,
) -> None:
    _ = clones.org("clone")
    clones.add("new")
    clones.github.add_repository("acme", "empty")
    (clones.work / "empty" / ".git").mkdir(parents=True)
    (clones.work / "plain").mkdir()
    clones.add("plain")
    clones.change("tools", behind=True)
    clones.change("site", behind=True, clean=False)
    report = clones.org("sync")
    assert "Updated tools" in report
    assert "Skipped site: local changes" in report
    assert "Skipped empty: the repository is empty on GitHub" in report
    assert "Skipped plain: not a git clone" in report
    assert "Not cloned: new" in report
    assert "Up to date: tools" in clones.org("sync")


def test_sync_leaves_a_clone_of_another_repository_alone(clones: Clones) -> None:
    _ = clones.org("clone")
    clones.change("tools", origin="https://github.com/other/tools.git", behind=True)
    clones.change("site", origin=None, behind=True)
    report = clones.org("sync")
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
def test_sync_accepts_every_form_of_the_origin_url(clones: Clones, url: str) -> None:
    _ = clones.org("clone")
    clones.change("tools", origin=url, behind=True)
    assert "Updated tools" in clones.org("sync")


def test_sync_leaves_a_clone_off_its_default_branch_alone(clones: Clones) -> None:
    _ = clones.org("clone")
    clones.change("tools", branch="feature", behind=True)
    report = clones.org("sync")
    assert "Skipped tools: not on main" in report
    assert clones.git.clones[(clones.work / "tools").absolute()].behind


def test_sync_leaves_a_diverged_clone_alone(clones: Clones) -> None:
    _ = clones.org("clone")
    clones.change("tools", diverged=True)
    assert "Skipped tools: `git pull` failed:" in clones.org("sync")


def test_a_failed_clone_stops_and_says_why_and_running_it_again_continues(
    clones: Clones,
) -> None:
    clones.git.unreachable.add("acme/tools")
    result = clones.run("clone")
    assert result.code == 1
    assert "Cloned site" in result.out + result.err
    assert (
        "Cloning tools failed, so the rest were not cloned: `gh repo clone` failed:" in result.err
    )
    assert (clones.work / "site").exists()
    assert not (clones.work / "tools").exists()
    clones.git.unreachable.clear()
    report = clones.org("clone")
    assert "Already in" in report
    assert "site" in report
    assert "Cloned tools" in report


@pytest.mark.parametrize("marker", [".git", "graftkit.toml"])
@pytest.mark.parametrize("command", ["clone", "sync"])
def test_clone_and_sync_refuse_a_folder_inside_a_repository(
    github: FakeGitHub, tmp_path: Path, marker: str, command: str
) -> None:
    repository = tmp_path / "repository"
    (repository / "src").mkdir(parents=True)
    if marker == ".git":
        (repository / marker).mkdir()
    else:
        _ = (repository / marker).write_text('[cli]\ncore = "0.1.0"\n')
    clones = Clones(tmp_path, github)
    into = repository / "src"
    result = run(None, "org", command, "--into", str(into), github=github, git=clones.git)
    assert result.code == 1
    err = " ".join(result.err.split())
    assert f"is inside {repository.resolve()}, a repository, so the clones would nest" in err
    assert "--into ~/code/acme" in err
    # Refused before the progress line starts.
    assert "Cloning" not in err
    assert "Syncing" not in err
    assert not clones.git.clones


@pytest.mark.parametrize("command", ["clone", "sync"])
def test_a_repository_itself_is_named_as_one(
    github: FakeGitHub, tmp_path: Path, command: str
) -> None:
    repository = tmp_path / "repository"
    (repository / ".git").mkdir(parents=True)
    clones = Clones(tmp_path, github)
    result = run(None, "org", command, "--into", str(repository), github=github, git=clones.git)
    assert result.code == 1
    err = " ".join(result.err.split())
    assert f"{repository.resolve()} is a repository, so the clones would nest in it." in err

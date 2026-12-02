"""``org``: the organisation's repositories, as the person can see them."""

from __future__ import annotations

import json

import pytest

from graftkit._core.skills.generate import generated_skill
from graftkit._core.workflows.describe import CommandEntry, Description
from graftkit.testing import FakeGitHub, run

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
    assert result.code != 0
    assert "organisation" in result.err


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

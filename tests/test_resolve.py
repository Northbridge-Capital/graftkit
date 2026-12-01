from __future__ import annotations

from collections.abc import Mapping

import pytest
from cli_interview_kit import CliError

from graftkit._core.config import SkillsConfig
from graftkit._core.settings import Settings
from graftkit._core.skills.resolve import Resolution, upstream_skills
from graftkit._core.skills.resolve import resolve as _resolve
from graftkit.testing import FakeGitHub

from fake_sources import VENDOR_REPO, content_release, standard, vendor_release

SETTINGS = Settings(content_repository="example/agent-skills")


def resolve(skills: SkillsConfig, fetcher: FakeGitHub, version: str) -> Resolution:
    return _resolve(skills, fetcher, version, SETTINGS)


def _config(sources: Mapping[str, object]) -> SkillsConfig:
    return SkillsConfig.model_validate({"harnesses": ["claude"], "sources": sources})


SHARED = {"version": "v1.0.0", "bundles": ["common"]}


def test_no_sources_resolves_offline() -> None:
    resolution = resolve(_config({}), FakeGitHub(), "0.1.0")
    assert resolution.skills == {}
    assert resolution.lock.sources == {}


def test_bundle_with_shared_and_reviewed_vendor_skills() -> None:
    resolution = resolve(_config({"shared": SHARED}), standard(), "0.1.0")
    assert sorted(resolution.skills) == ["alpha", "git-commit"]
    assert resolution.skills["alpha"].source == "acme"
    assert "references/a.md" in resolution.skills["alpha"].files
    acme = resolution.lock.sources["acme"]
    assert acme.pinned_by == "shared@v1.0.0"
    assert acme.overrides is None
    assert resolution.legal == {"acme": {"LICENSE": b"Apache-2.0"}}
    assert set(resolution.lock.sources["shared"].skills) == {"git-commit"}


def test_direct_vendor_all_with_exclude_and_override() -> None:
    sources = {
        "shared": {**SHARED, "skills": ["python-style"]},
        "acme": {"version": "v2", "skills": ["*"], "exclude": ["gamma"]},
    }
    resolution = resolve(_config(sources), standard(), "0.1.0")
    assert sorted(resolution.skills) == ["alpha", "beta", "git-commit", "python-style"]
    acme = resolution.lock.sources["acme"]
    assert (acme.tag, acme.pinned_by, acme.overrides) == ("v2", "repo", "v1")
    assert b"v2" in resolution.skills["alpha"].files["SKILL.md"]


def test_exclude_bundled_vendor_skill() -> None:
    sources = {"shared": {**SHARED, "exclude": ["acme/alpha"]}}
    resolution = resolve(_config(sources), standard(), "0.1.0")
    assert sorted(resolution.skills) == ["git-commit"]
    assert "acme" not in resolution.lock.sources


def test_moved_tag_fails() -> None:
    fetcher = standard()
    _ = fetcher.publish(VENDOR_REPO, "v1", vendor_release("alpha", extra="moved"))
    with pytest.raises(CliError, match="the tag moved"):
        _ = resolve(_config({"shared": SHARED}), fetcher, "0.1.0")


def test_changed_content_fails() -> None:
    fetcher = standard()
    commit = fetcher.tags[VENDOR_REPO]["v1"]
    fetcher.commits[commit]["skills/alpha/SKILL.md"] = b"tampered"
    with pytest.raises(CliError, match="differ from what"):
        _ = resolve(_config({"shared": SHARED}), fetcher, "0.1.0")


@pytest.mark.parametrize(
    ("sources", "message"),
    [
        ({"shared": {"version": "v1.0.0", "bundles": ["comon"]}}, "did you mean `common`"),
        ({"shared": {**SHARED, "exclude": ["nothing"]}}, "no selected bundle has"),
        ({"shared": {**SHARED, "skills": ["python-styl"]}}, "no shared skill `python-styl`"),
        ({"shared": SHARED, "other": {"version": "v1", "skills": ["x"]}}, "not on the allow-list"),
        (
            {"shared": SHARED, "acme": {"version": "v1", "skills": ["alfa"]}},
            "did you mean `alpha`",
        ),
        ({"shared": {"version": "v9.9.9"}}, "404"),
    ],
)
def test_resolution_errors(sources: dict[str, object], message: str) -> None:
    with pytest.raises(CliError, match=message):
        _ = resolve(_config(sources), standard(), "0.1.0")


def test_clash_between_sources() -> None:
    fetcher = standard()
    _ = content_release(fetcher, "v1.1.0", shared=("git-commit", "alpha"))
    sources = {
        "shared": {"version": "v1.1.0", "skills": ["alpha"]},
        "acme": {"version": "v1", "skills": ["alpha"]},
    }
    with pytest.raises(CliError, match="comes from both"):
        _ = resolve(_config(sources), fetcher, "0.1.0")


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"requires_core": ">=2"}, "needs graftkit >=2"),
        ({"requires_core": "not a spec"}, "invalid requires_core"),
        ({"schema": 2}, "content schema 2"),
        ({"bundles": '[bundles.x]\nskills = ["nope"]\n'}, "no shared skill `nope`"),
        ({"bundles": '[bundles.x]\nskills = ["other/a"]\n'}, "`other` is not allow-listed"),
        (
            {"vendors": f'[vendors.acme]\nrepository = "{VENDOR_REPO}"\n'},
            "vendor `acme` has no version",
        ),
        ({"reviewed": {}}, "does not record acme v1"),
        ({"bundles": '[bundles.x]\ndescription = "d"\nskills = ["git-commit"]\n'}, "description"),
        ({"bundles": '[bundles.x]\nskills = ["acme/beta"]\n'}, "does not record acme/beta"),
        ({"bundles": "[bundles.x]\nskills = 3\n"}, "not a valid content release"),
        ({"bundles": "[bundles\n"}, "not valid TOML"),
        ({"vendors": '[vendors.Bad]\nrepository = "a/b"\n'}, "invalid vendor name"),
        ({"shared": ("git-commit", "Bad_Name")}, "invalid shared skill name `Bad_Name`"),
    ],
)
def test_broken_content_release(kwargs: dict[str, object], message: str) -> None:
    fetcher = standard()
    _ = content_release(fetcher, "v2.0.0", **kwargs)  # pyright: ignore[reportArgumentType]
    with pytest.raises(CliError, match=message):
        _ = resolve(_config({"shared": {"version": "v2.0.0"}}), fetcher, "0.1.0")


def test_not_a_content_repository() -> None:
    fetcher = standard()
    _ = fetcher.publish("example/agent-skills", "v3.0.0", {"README.md": b"x"})
    with pytest.raises(CliError, match="is it a content repository"):
        _ = resolve(_config({"shared": {"version": "v3.0.0"}}), fetcher, "0.1.0")


def test_repo_pin_at_the_reviewed_version_is_verified_not_an_override() -> None:
    fetcher = standard()
    sources = {"shared": SHARED, "acme": {"version": "v1", "skills": ["beta"]}}
    acme = resolve(_config(sources), fetcher, "0.1.0").lock.sources["acme"]
    assert (acme.pinned_by, acme.overrides) == ("repo", None)
    commit = fetcher.tags[VENDOR_REPO]["v1"]
    fetcher.commits[commit]["skills/alpha/SKILL.md"] = b"tampered"
    with pytest.raises(CliError, match="differ from what"):
        _ = resolve(_config(sources), fetcher, "0.1.0")


def test_future_vendors_lock_format() -> None:
    import json

    fetcher = standard()
    commit = content_release(fetcher, "v4.0.0")
    fetcher.commits[commit]["vendors.lock"] = json.dumps(
        {"lock_version": 2, "vendors": {}}
    ).encode()
    with pytest.raises(CliError, match=r"vendors\.lock has format 2"):
        _ = resolve(_config({"shared": {"version": "v4.0.0"}}), fetcher, "0.1.0")


def test_upstream_skills_are_found_at_any_depth() -> None:
    files = {
        "plugins/a/skills/one/SKILL.md": b"1",
        "plugins/a/skills/one/references/r.md": b"r",
        "plugins/a/skills/one/assets/nested/SKILL.md": b"part of one",
        "plugins/b/skills/two/SKILL.md": b"2",
        "plugins/README.md": b"not a skill",
        "other/three/SKILL.md": b"outside the path",
    }
    skills = upstream_skills(files, "plugins")
    assert skills == {
        "one": {
            "SKILL.md": b"1",
            "references/r.md": b"r",
            "assets/nested/SKILL.md": b"part of one",
        },
        "two": {"SKILL.md": b"2"},
    }


def test_upstream_skills_with_the_same_name_fail() -> None:
    files = {"plugins/a/skills/one/SKILL.md": b"", "plugins/b/skills/one/SKILL.md": b""}
    with pytest.raises(CliError, match="Two skills below `plugins` are named `one`"):
        _ = upstream_skills(files, "plugins")


def test_a_source_skill_with_the_generated_name_is_refused() -> None:
    fetcher = standard()
    _ = content_release(fetcher, "v1.1.0", shared=("git-commit", "graftkit"))
    with pytest.raises(CliError, match="the name of the skill graftkit generates"):
        _ = resolve(
            _config({"shared": {"version": "v1.1.0", "skills": ["graftkit"]}}), fetcher, "0.1.0"
        )


def test_vendor_folders_that_are_not_valid_skill_names_are_not_skills() -> None:
    fetcher = standard()
    _ = fetcher.publish(VENDOR_REPO, "v3", vendor_release("alpha", ".hidden", "Upper"))
    sources = {"shared": SHARED, "acme": {"version": "v3", "skills": ["*"]}}
    assert set(resolve(_config(sources), fetcher, "0.1.0").skills) == {"alpha", "git-commit"}


def test_the_fake_github_reports_an_unknown_commit_as_gh_does() -> None:
    with pytest.raises(CliError, match="HTTP 404"):
        _ = FakeGitHub().files("o/r", "0" * 40, ("",))

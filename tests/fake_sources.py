"""An in-memory GitHub, and builders for content releases and vendor releases."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping

from graftkit import __version__
from graftkit._core.skills.content import content_hash
from graftkit.testing import FakeGitHub

VENDOR_REPO = "acme/agent-skills"
CONTENT_REPOSITORY = "example/agent-skills"
CORE = f'[cli]\ncore = "{__version__}"\n'
"""A root pinning the running core, so nothing delegates."""


def skill_md(name: str, body: str = "Body.") -> bytes:
    return f"---\nname: {name}\ndescription: Use for {name}.\n---\n\n{body}\n".encode()


class OfflineFetcher(FakeGitHub):
    """Fails on any question: proves a command stays offline."""

    def latest_release(self, repository: str) -> str:
        raise AssertionError("went online")

    def resolve(self, repository: str, tag: str) -> str:
        raise AssertionError("went online")

    def files(self, repository: str, commit: str, folders: Iterable[str]) -> dict[str, bytes]:
        raise AssertionError("went online")


def manifest(requires_core: str = ">=0.1", schema: int = 1) -> bytes:
    """Return a content release's graftkit-content.toml."""
    return f'schema = {schema}\nrequires_core = "{requires_core}"\n'.encode()


def vendor_release(*names: str, extra: str = "") -> dict[str, bytes]:
    files = {"LICENSE": b"Apache-2.0", "README.md": b"readme"}
    for name in names:
        files[f"skills/{name}/SKILL.md"] = skill_md(name, extra or "Body.")
        files[f"skills/{name}/references/a.md"] = b"ref"
    return files


def skill_hash(release: Mapping[str, bytes], name: str) -> str:
    prefix = f"skills/{name}/"
    return content_hash(
        {
            path.removeprefix(prefix): data
            for path, data in release.items()
            if path.startswith(prefix)
        }
    )


def content_release(
    fetcher: FakeGitHub,
    tag: str,
    *,
    shared: Iterable[str] = ("git-commit", "python-style"),
    bundles: str = '[bundles.common]\nskills = ["git-commit", "acme/alpha"]\n',
    vendors: str | None = None,
    reviewed: Mapping[str, object] | None = None,
    requires_core: str = ">=0.1",
    schema: int = 1,
) -> str:
    """Publish a content release; by default the acme vendor at v1 is reviewed."""
    if vendors is None:
        vendors = f'[vendors.acme]\nrepository = "{VENDOR_REPO}"\nversion = "v1"\n'
    if reviewed is None:
        commit = fetcher.tags[VENDOR_REPO]["v1"]
        release = fetcher.commits[commit]
        reviewed = {
            "acme": {
                "repository": VENDOR_REPO,
                "tag": "v1",
                "commit": commit,
                "skills": {"alpha": skill_hash(release, "alpha")},
            }
        }
    files: dict[str, bytes] = {
        "graftkit-content.toml": manifest(requires_core, schema),
        "bundles.toml": bundles.encode(),
        "vendors.toml": vendors.encode(),
        "vendors.lock": json.dumps({"lock_version": 1, "vendors": reviewed}).encode(),
        "README.md": b"content",
    }
    for name in shared:
        files[f"skills/{name}/SKILL.md"] = skill_md(name)
    return fetcher.publish(CONTENT_REPOSITORY, tag, files)


def standard() -> FakeGitHub:
    """A vendor with v1 and v2 and a content release v1.0.0 reviewing vendor v1."""
    fetcher = FakeGitHub()
    _ = fetcher.publish(VENDOR_REPO, "v1", vendor_release("alpha", "beta", "gamma"))
    _ = fetcher.publish(VENDOR_REPO, "v2", vendor_release("alpha", "beta", "gamma", extra="v2"))
    _ = content_release(fetcher, "v1.0.0")
    return fetcher

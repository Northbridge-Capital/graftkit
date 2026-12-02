"""Builders shared by the tests: roots, releases, extensions and fakes."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import TypedDict

from cli_interview_kit import Command

from graftkit import Extension, Repo, __version__
from graftkit._core.skills.content import content_hash
from graftkit.testing import FakeGitHub

VENDOR_REPO = "acme/agent-skills"
CONTENT_REPOSITORY = "example/agent-skills"
CORE = f'[cli]\ncore = "{__version__}"\n'
"""A root pinning the running core, so nothing delegates."""

GENERATED_SKILL_FILE = Path(".agents/skills/graftkit/SKILL.md")


def git(*args: str, cwd: Path) -> str:
    """Run git in a folder and return its output; fail the test if it fails."""
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout


def skills_root(*harnesses: str) -> str:
    """Return a root config pinning the running core and serving these harnesses."""
    listed = ", ".join(f'"{harness}"' for harness in harnesses)
    return CORE + f"\n[skills]\nharnesses = [{listed}]\n"


def command_extension(*names: str, annotations: dict[str, str] | None = None) -> Extension:
    """Return an extension named ``acme`` with one no-op command per name."""

    def commands(repo: Repo) -> tuple[Command, ...]:
        return tuple(
            Command(
                name=name,
                help="Deploy the bundle.",
                annotations=annotations or {},
                run=lambda invocation: None,
            )
            for name in names
        )

    return Extension(name="acme", commands=commands)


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


class ReleaseOptions(TypedDict, total=False):
    """The keyword arguments of ``content_release``, for tests that vary one of them."""

    shared: Iterable[str]
    bundles: str
    vendors: str | None
    reviewed: Mapping[str, object] | None
    requires_core: str
    schema: int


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

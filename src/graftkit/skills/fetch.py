"""Read-only access to the repositories skills come from, through the GitHub CLI.

Three questions are asked of a repository: the latest release tag, the commit a tag points to,
and the files under some folders at a commit. ``GitHubCLI`` answers them with ``gh api``, so
authentication is whatever ``gh`` uses: ``gh auth login`` on a workstation, ``GH_TOKEN`` in CI.
The tool never reads or stores a token itself. Tests answer from memory
(``graftkit.testing.FakeGitHub``).
"""

from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
import tarfile
from collections.abc import Iterable
from pathlib import Path, PurePosixPath
from typing import Protocol, runtime_checkable

from cli_interview_kit import CliError

from graftkit.identity import env_var, user_folder

GH_INSTALL = "Install the GitHub CLI (https://cli.github.com) and run `gh auth login`."
_TIMEOUT_SECONDS = 300  # a release tarball can be large
CACHE_ENV = env_var("CACHE")
"""Overrides where downloaded archives are cached."""
_HTTP_STATUS = re.compile(r"HTTP (\d{3})")
_SHA = re.compile(r"^[0-9a-f]{40}$")
_HINTS = {
    "401": "is `gh` logged in? Run `gh auth status`",
    "403": "rate limited, or no access; run `gh auth status`",
    "404": "does it exist, and can your `gh` login read it?",
}


# Runtime-checkable because ``Context`` holds one: pydantic validates the field with isinstance.
@runtime_checkable
class Fetcher(Protocol):
    """What the skills commands need to know about a repository."""

    def latest_release(self, repository: str) -> str:
        """Return the tag of the repository's latest release."""
        ...

    def resolve(self, repository: str, tag: str) -> str:
        """Return the commit a tag points to."""
        ...

    # Paths are relative to the repository root; ``""`` as a folder means root files only.
    def files(self, repository: str, commit: str, folders: Iterable[str]) -> dict[str, bytes]:
        """Return the files under the given folders (or the given files) at a commit."""
        ...


# Tarballs are kept in a cache folder keyed by repository and commit SHA. A commit's content never
# changes, so a cached archive never goes stale; delete the folder to reclaim space.
class GitHubCLI:
    """A ``Fetcher`` over ``gh api``, downloading each commit at most once."""

    def __init__(self) -> None:
        self._archives: dict[tuple[str, str], dict[str, bytes]] = {}
        self._cache = default_cache_dir()

    def latest_release(self, repository: str) -> str:
        """Return the tag of a repository's latest release."""
        tag = self._api(f"repos/{repository}/releases/latest", "--jq", ".tag_name")
        if not tag.strip():
            raise CliError(f"{repository} has no release; name a tag with --to.")
        return tag.decode().strip()

    def resolve(self, repository: str, tag: str) -> str:
        """Return the commit a tag points to."""
        sha = (
            self._api(
                f"repos/{repository}/commits/{tag}", "-H", "Accept: application/vnd.github.sha"
            )
            .decode()
            .strip()
        )
        if not _SHA.fullmatch(sha):
            raise CliError(f"GitHub answered `{sha[:60]}` for {repository} {tag}, not a commit.")
        return sha

    def files(self, repository: str, commit: str, folders: Iterable[str]) -> dict[str, bytes]:
        """Return the files under some folders at a commit, from one tarball download."""
        key = (repository, commit)
        if key not in self._archives:
            self._archives[key] = untar(self._archive(repository, commit))
        return select_files(self._archives[key], folders)

    def _archive(self, repository: str, commit: str) -> bytes:
        """Return a commit's tarball, from the cache when it holds it."""
        path = self._cache / repository.replace("/", "__") / f"{commit}.tar.gz"
        if path.is_file():
            return path.read_bytes()
        archive = self._api(f"repos/{repository}/tarball/{commit}")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            partial = path.with_suffix(f".{os.getpid()}.partial")
            _ = partial.write_bytes(archive)
            _ = partial.replace(path)
        except OSError:
            pass  # A cache that cannot be written only costs a download next time.
        return archive

    def _api(self, *args: str) -> bytes:
        """Run ``gh api`` and return its output."""
        gh = shutil.which("gh")
        if gh is None:
            raise CliError(f"This needs GitHub access. {GH_INSTALL}")
        try:
            result = subprocess.run(  # noqa: S603 -- a resolved path, arguments from code
                [gh, "api", *args], capture_output=True, check=False, timeout=_TIMEOUT_SECONDS
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise CliError(f"`gh api {args[0]}` did not run: {error}.") from error
        if result.returncode != 0:
            message = result.stderr.decode(errors="replace").strip() or "no output"
            status = _HTTP_STATUS.search(message)
            hint = f" ({_HINTS[status.group(1)]})" if status and status.group(1) in _HINTS else ""
            raise CliError(f"`gh api {args[0]}` failed: {message}{hint}.")
        return result.stdout


def default_cache_dir() -> Path:
    """Return where downloaded archives are cached."""
    if explicit := os.environ.get(CACHE_ENV):
        return Path(explicit)
    return user_folder("cache")


def select_files(files: dict[str, bytes], folders: Iterable[str]) -> dict[str, bytes]:
    """Return the files under the given folders, or equal to them."""
    wanted = list(folders)
    return {
        path: data
        for path, data in files.items()
        if any(
            ("/" not in path) if folder == "" else (path == folder or path.startswith(f"{folder}/"))
            for folder in wanted
        )
    }


def untar(archive: bytes) -> dict[str, bytes]:
    """Return a GitHub tarball's files, without its top folder."""
    files: dict[str, bytes] = {}
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        for member in tar:
            parts = PurePosixPath(member.name).parts[1:]
            # Only regular files, and only paths that stay inside the folder they are written to
            # on every platform: no `..`, and no backslash, which Windows reads as a separator.
            if not member.isfile() or not parts or ".." in parts or any("\\" in p for p in parts):
                continue
            handle = tar.extractfile(member)
            if handle is not None:
                files["/".join(parts)] = handle.read()
    return files

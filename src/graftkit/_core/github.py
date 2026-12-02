"""Read-only access to GitHub through the GitHub CLI: releases, archives and repositories.

Authentication is whatever ``gh`` uses; the tool never reads or stores a token itself.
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
from typing import Literal, Protocol, runtime_checkable

from cli_interview_kit import CliError
from pydantic import ConfigDict, Field, TypeAdapter, ValidationError

from graftkit._core.errors import one_line
from graftkit._core.identity import env_var, user_folder
from graftkit._core.models import FrozenModel
from graftkit._core.patterns import REPOSITORY_NAME
from graftkit._core.readme import README_FILE
from graftkit._core.skills.generate import GENERATED_SKILL_FILE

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


Permission = Literal["ADMIN", "MAINTAIN", "WRITE", "TRIAGE", "READ"]
"""A person's access to a repository, as GitHub reports it."""

# Aliases give GitHub's fields the models' names; ``HEAD:path`` is null for a missing file.
_REPOSITORIES_QUERY = f"""
query($organisation: String!, $cursor: String, $files: Boolean!) {{
  organization(login: $organisation) {{
    repositories(first: 100, after: $cursor, orderBy: {{field: NAME, direction: ASC}}) {{
      page: pageInfo {{ more: hasNextPage, cursor: endCursor }}
      nodes {{
        name
        description
        archived: isArchived
        permission: viewerPermission
        topics: repositoryTopics(first: 20) {{ nodes {{ topic {{ name }} }} }}
        head: defaultBranchRef {{ branch: name, target {{ commit: oid }} }}
        readme: object(expression: "HEAD:{README_FILE}") @include(if: $files) {{ ...text }}
        skill: object(expression: "HEAD:{GENERATED_SKILL_FILE}") @include(if: $files) {{ ...text }}
      }}
    }}
  }}
}}

fragment text on Blob {{ text, truncated: isTruncated }}
"""


class Repository(FrozenModel):
    """One repository of an organisation, as the person asking can see it."""

    name: str = Field(
        pattern=REPOSITORY_NAME, description="The repository's name, without the organisation."
    )
    description: str = Field(description="GitHub's description of it; empty when it has none.")
    topics: tuple[str, ...] = Field(description="Its GitHub topics.")
    permission: Permission | None = Field(
        description="The person's access to it, or None when GitHub does not say."
    )
    archived: bool = Field(description="Whether it is archived.")
    branch: str | None = Field(description="Its default branch, or None for an empty repository.")
    commit: str | None = Field(
        description="Its default branch's head, or None for an empty repository."
    )


class RepositorySnapshot(Repository):
    """A repository with the files graftkit reads from it at its head."""

    readme: str | None = Field(description="Its README at the head, if it has one and was read.")
    skill: str | None = Field(
        description="Its generated graftkit skill at the head, if it has one and was read."
    )


class CodeMatch(FrozenModel):
    """A file of an organisation whose content matched a code search."""

    repository: str = Field(description="The repository's name, without the organisation.")
    path: str = Field(description="The file's path in the repository.")
    url: str = Field(description="The file on GitHub, at the commit searched.")
    fragments: tuple[str, ...] = Field(description="The passages that matched, as GitHub cut them.")


# Runtime-checkable because ``Context`` holds one: pydantic validates the field with isinstance.
@runtime_checkable
class Fetcher(Protocol):
    """What graftkit asks of GitHub."""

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

    # Only the map reads the files, so the other commands neither fetch them nor fail on them.
    def organisation_repositories(
        self, organisation: str, *, files: bool
    ) -> tuple[RepositorySnapshot, ...]:
        """Return every repository of an organisation the caller can read, with ``files`` read."""
        ...

    def search_code(
        self, organisation: str, query: str, repository: str | None, limit: int
    ) -> tuple[CodeMatch, ...]:
        """Return up to ``limit`` files of the organisation, or of one repository, matching."""
        ...


# Cached by commit SHA, whose content never changes, so an archive never goes stale.
class GitHubCLI:
    """A ``Fetcher`` over ``gh api``, downloading each commit at most once."""

    def __init__(self) -> None:
        self._archives: dict[tuple[str, str], dict[str, bytes]] = {}
        self._cache = default_cache_dir()

    def latest_release(self, repository: str) -> str:
        """Return the tag of a repository's latest release."""
        tag = self._gh("api", f"repos/{repository}/releases/latest", "--jq", ".tag_name")
        if not tag.strip():
            raise CliError(f"{repository} has no release; name a tag with --to.")
        return tag.decode().strip()

    def resolve(self, repository: str, tag: str) -> str:
        """Return the commit a tag points to."""
        sha = (
            self._gh(
                "api",
                f"repos/{repository}/commits/{tag}",
                "-H",
                "Accept: application/vnd.github.sha",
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

    # Sequential pages: one query per 100 repositories is quick at an organisation's size.
    def organisation_repositories(
        self, organisation: str, *, files: bool
    ) -> tuple[RepositorySnapshot, ...]:
        """Return every repository of an organisation the caller can read, with ``files`` read."""
        found: list[RepositorySnapshot] = []
        cursor: str | None = None
        while True:
            variables = ["-f", f"organisation={organisation}", "-F", f"files={str(files).lower()}"]
            if cursor is not None:
                variables += ["-f", f"cursor={cursor}"]
            raw = self._gh("api", "graphql", "-f", f"query={_REPOSITORIES_QUERY}", *variables)
            page = _repositories_page(raw, organisation)
            found += [node.snapshot() for node in page.nodes]
            if not page.page.more:
                return tuple(found)
            if page.page.cursor is None:
                raise CliError(
                    f"GitHub said more of {organisation}'s repositories follow, but not where."
                )
            cursor = page.page.cursor

    def search_code(
        self, organisation: str, query: str, repository: str | None, limit: int
    ) -> tuple[CodeMatch, ...]:
        """Return up to ``limit`` files of the organisation, or of one repository, matching."""
        scope = ["--repo", f"{organisation}/{repository}"] if repository else []
        raw = self._gh(
            "search",
            "code",
            "--owner",
            organisation,
            *scope,
            "--limit",
            str(limit),
            "--json",
            "repository,path,url,textMatches",
            "--",  # Everything after it is the query, even a word starting with a dash.
            query,
        )
        try:
            hits = _HITS.validate_json(raw)
        except ValidationError as error:
            message = f"GitHub's search answer was not understood: {one_line(error)}."
            raise CliError(message) from error
        return tuple(hit.match() for hit in hits)

    def _archive(self, repository: str, commit: str) -> bytes:
        """Return a commit's tarball, from the cache when it holds it."""
        path = self._cache / repository.replace("/", "__") / f"{commit}.tar.gz"
        if path.is_file():
            return path.read_bytes()
        archive = self._gh("api", f"repos/{repository}/tarball/{commit}")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            partial = path.with_suffix(f".{os.getpid()}.partial")
            _ = partial.write_bytes(archive)
            _ = partial.replace(path)
        except OSError:
            pass  # A cache that cannot be written only costs a download next time.
        return archive

    def _gh(self, *args: str) -> bytes:
        """Run ``gh`` and return its output."""
        gh = shutil.which("gh")
        if gh is None:
            raise CliError(f"This needs GitHub access. {GH_INSTALL}")
        command = " ".join(("gh", *args[:2]))
        try:
            result = subprocess.run(  # noqa: S603 -- a resolved path, arguments from code
                [gh, *args], capture_output=True, check=False, timeout=_TIMEOUT_SECONDS
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise CliError(f"`{command}` did not run: {error}.") from error
        if result.returncode != 0:
            message = result.stderr.decode(errors="replace").strip() or "no output"
            status = _HTTP_STATUS.search(message)
            hint = f" ({_HINTS[status.group(1)]})" if status and status.group(1) in _HINTS else ""
            raise CliError(f"`{command}` failed: {message}{hint}.")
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
            # Windows reads a backslash as a separator, so such a name could escape the folder.
            if not member.isfile() or not parts or ".." in parts or any("\\" in p for p in parts):
                continue
            handle = tar.extractfile(member)
            if handle is not None:
                files["/".join(parts)] = handle.read()
    return files


class _Topic(FrozenModel):
    """A topic as GraphQL returns it."""

    name: str = Field(description="The topic.")


class _TopicNode(FrozenModel):
    """One topic entry of a repository."""

    topic: _Topic = Field(description="The topic.")


class _Topics(FrozenModel):
    """A repository's topics."""

    nodes: tuple[_TopicNode, ...] = Field(description="The topic entries.")


class _Blob(FrozenModel):
    """A file's text at the head."""

    text: str | None = Field(default=None, description="The text, None for a binary file.")
    truncated: bool = Field(default=False, description="Whether GitHub cut the text short.")


class _Target(FrozenModel):
    """The commit a branch points to."""

    commit: str = Field(description="Its SHA.")


class _Head(FrozenModel):
    """A repository's default branch."""

    branch: str = Field(description="Its name.")
    target: _Target = Field(description="Its head.")


class _Node(FrozenModel):
    """One repository as GraphQL returns it."""

    name: str = Field(pattern=REPOSITORY_NAME, description="The repository's name.")
    description: str | None = Field(description="Its description, if any.")
    archived: bool = Field(description="Whether it is archived.")
    permission: Permission | None = Field(description="The caller's access.")
    topics: _Topics = Field(description="Its topics.")
    head: _Head | None = Field(description="Its default branch, None when empty.")
    # A folder at the path matches no fragment and comes back as ``{}``: no text.
    readme: _Blob | None = Field(default=None, description="Its README, if any and asked for.")
    skill: _Blob | None = Field(
        default=None, description="Its generated skill, if any and asked for."
    )

    def snapshot(self) -> RepositorySnapshot:
        """Return the repository as the rest of graftkit sees it."""
        return RepositorySnapshot(
            name=self.name,
            description=self.description or "",
            topics=tuple(node.topic.name for node in self.topics.nodes),
            permission=self.permission,
            archived=self.archived,
            branch=self.head.branch if self.head else None,
            commit=self.head.target.commit if self.head else None,
            readme=self._text(self.readme, README_FILE),
            skill=self._text(self.skill, GENERATED_SKILL_FILE),
        )

    def _text(self, blob: _Blob | None, path: str) -> str | None:
        """Return a file's text, failing loudly rather than pass on part of it."""
        if blob is not None and blob.truncated:
            raise CliError(f"GitHub cut {self.name}'s {path} short; it is too large to read.")
        return blob.text if blob is not None else None


class _PageInfo(FrozenModel):
    """Where a page of results ends."""

    more: bool = Field(description="Whether another page follows.")
    cursor: str | None = Field(description="Where the next page starts.")


class _Repositories(FrozenModel):
    """One page of an organisation's repositories."""

    page: _PageInfo = Field(description="Where the page ends.")
    nodes: tuple[_Node, ...] = Field(description="The repositories on it.")


class _Organisation(FrozenModel):
    """An organisation as GraphQL returns it."""

    repositories: _Repositories = Field(description="A page of its repositories.")


class _Data(FrozenModel):
    """The data of a repositories answer."""

    organization: _Organisation | None = Field(description="The organisation, None if unseen.")


class _Error(FrozenModel):
    """One GraphQL error; its other fields are not needed."""

    model_config = ConfigDict(extra="ignore")

    message: str = Field(description="What went wrong.")


class _Answer(FrozenModel):
    """A whole GraphQL answer about an organisation's repositories."""

    data: _Data | None = Field(default=None, description="The data, when there is any.")
    errors: tuple[_Error, ...] = Field(default=(), description="Errors GitHub reported.")


def _repositories_page(raw: bytes, organisation: str) -> _Repositories:
    """Validate one page of GitHub's answer, failing loudly on anything unexpected."""
    try:
        answer = _Answer.model_validate_json(raw)
    except ValidationError as error:
        raise CliError(
            f"GitHub's answer about {organisation}'s repositories was not understood: "
            f"{one_line(error)}."
        ) from error
    if answer.errors:
        raise CliError("; ".join(error.message for error in answer.errors) + ".")
    if answer.data is None or answer.data.organization is None:
        raise CliError(f"No organisation `{organisation}` is visible to your `gh` login.")
    return answer.data.organization.repositories


class _HitRepository(FrozenModel):
    """The repository of a search hit; its other fields are not needed."""

    model_config = ConfigDict(extra="ignore")

    name: str = Field(alias="nameWithOwner", description="``owner/name``.")


class _TextMatch(FrozenModel):
    """One passage of a search hit; its other fields are not needed."""

    model_config = ConfigDict(extra="ignore")

    fragment: str = Field(description="The passage.")


class _Hit(FrozenModel):
    """One file ``gh search code --json`` returns."""

    repository: _HitRepository = Field(description="Its repository.")
    path: str = Field(description="Its path.")
    url: str = Field(description="Its page on GitHub.")
    text_matches: tuple[_TextMatch, ...] = Field(alias="textMatches", description="Its passages.")

    def match(self) -> CodeMatch:
        """Return the hit as the rest of graftkit sees it."""
        return CodeMatch(
            repository=self.repository.name.partition("/")[2],
            path=self.path,
            url=self.url,
            fragments=tuple(text.fragment for text in self.text_matches),
        )


_HITS = TypeAdapter(tuple[_Hit, ...])

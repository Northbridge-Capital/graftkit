"""Test helpers for extensions and for the core: part of the public API.

Also available as pytest fixtures: ``graftkit_root``, ``graftkit_run``, ``fake_github`` and
``fake_git``.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import textwrap
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING

from cli_interview_kit import CliError
from pydantic import Field

from graftkit._core.conformance import check_extension
from graftkit._core.context import Context
from graftkit._core.extension import Extension
from graftkit._core.git import Git, refuse_unless_writer
from graftkit._core.github import (
    CACHE_ENV,
    CodeMatch,
    Fetcher,
    Permission,
    Repository,
    RepositorySnapshot,
    select_files,
    unseen_organisation,
)
from graftkit._core.identity import CONFIG_FILE, env_var
from graftkit._core.launcher import DELEGATED_ENV, run_here
from graftkit._core.models import FrozenModel
from graftkit._core.readme import README_FILE
from graftkit._core.root import ROOT_ENV, Repo
from graftkit._core.settings import SETTINGS_ENV, Settings
from graftkit._core.skills.generate import GENERATED_SKILL_FILE

if TYPE_CHECKING:
    import pytest

__all__ = [
    "FakeClone",
    "FakeGit",
    "FakeGitHub",
    "PullRequest",
    "Result",
    "assert_conformant",
    "isolate",
    "make_root",
    "run",
]


def isolate(monkeypatch: pytest.MonkeyPatch, folder: Path) -> None:
    """Keep the developer's environment out of a test: root, user config, settings, cache.

    Parameters
    ----------
    monkeypatch
        The test's monkeypatch.
    folder
        A temporary folder for the (absent) user config and the cache.
    """
    monkeypatch.delenv(ROOT_ENV, raising=False)
    monkeypatch.delenv(DELEGATED_ENV, raising=False)
    monkeypatch.setenv(SETTINGS_ENV, str(folder / "no-user-config.toml"))
    monkeypatch.setenv(CACHE_ENV, str(folder / "cache"))
    for name in Settings.model_fields:
        monkeypatch.delenv(env_var(name), raising=False)


class Result(FrozenModel):
    """What a command run printed and returned."""

    code: int = Field(description="The exit code.")
    out: str = Field(description="Everything printed to stdout.")
    err: str = Field(description="Everything printed to stderr.")


def make_root(folder: Path, config: str) -> Path:
    """Create a root: a folder holding ``graftkit.toml``.

    Parameters
    ----------
    folder
        The folder, created if missing.
    config
        The ``graftkit.toml`` content; dedented.

    Returns
    -------
    The folder.
    """
    folder.mkdir(parents=True, exist_ok=True)
    _ = (folder / CONFIG_FILE).write_text(textwrap.dedent(config), encoding="utf-8")
    return folder


def run(
    root: Path | None,
    *args: str,
    extension: Extension | None = None,
    github: Fetcher | None = None,
    git: Git | None = None,
) -> Result:
    """Run the CLI in a root, in this process, and capture what it printed.

    Parameters
    ----------
    root
        The root, or None to run outside any repository.
    extension
        An extension to use as the root's instead of its entry point, so an extension tests its
        commands before its package is installed. Ignored outside a root.
    github
        Read access to GitHub, e.g. a ``FakeGitHub``; default the real ``gh``.
    git
        Changes checkouts and opens pull requests, e.g. a ``FakeGit``; default the real ``git``
        and ``gh``.
    args
        The arguments after ``graftkit``.

    Returns
    -------
    The result.
    """
    context = Context.load(root, github, git, extension)
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = run_here(context, list(args))
        except SystemExit as exit_:  # argparse usage errors
            code = 0 if exit_.code is None else exit_.code if isinstance(exit_.code, int) else 2
    return Result(code=code, out=out.getvalue(), err=err.getvalue())


def assert_conformant(extension: Extension, root: Path) -> None:
    """Fail unless an extension follows the command standard.

    Parameters
    ----------
    extension
        The extension.
    root
        A root to build its commands for.

    Raises
    ------
    AssertionError
        Listing every violation.
    """
    problems = check_extension(extension, Repo.load(root))
    if problems:
        raise AssertionError("Extension does not conform:\n- " + "\n- ".join(problems))


class FakeGitHub:
    """An in-memory ``Fetcher``: publish releases, then let the skills commands read them.

    Attributes
    ----------
    tags
        Each repository's tags and the commits they point to.
    commits
        Each published commit's files by path.
    latest
        Each repository's latest release tag.
    organisations
        Each organisation's repositories, as ``add_repository`` added them.

    Methods
    -------
    publish
        Publish a release, or move a tag.
    add_repository
        Add a repository to an organisation.
    latest_release
        Return the last tag published for a repository.
    resolve
        Return the commit a tag points to.
    files
        Return the files under some folders at a commit.
    organisation_repositories
        Return an organisation's repositories, by name.
    search_code
        Return the files of an organisation's repositories that contain a text.
    """

    def __init__(self) -> None:
        self.tags: dict[str, dict[str, str]] = {}
        self.commits: dict[str, dict[str, bytes]] = {}
        self.latest: dict[str, str] = {}
        self.organisations: dict[str, dict[str, Repository]] = {}

    def publish(self, repository: str, tag: str, files: Mapping[str, bytes]) -> str:
        """Publish a release (or move a tag) and return its fake commit.

        Parameters
        ----------
        repository
            ``owner/name``.
        tag
            The tag; publishing the same tag again moves it.
        files
            The release's files by path.

        Returns
        -------
        The commit.
        """
        payload = json.dumps({path: data.hex() for path, data in sorted(files.items())})
        commit = hashlib.sha256(f"{repository}@{tag}:{payload}".encode()).hexdigest()[:40]
        self.tags.setdefault(repository, {})[tag] = commit
        self.commits[commit] = dict(files)
        self.latest[repository] = tag
        return commit

    def add_repository(
        self,
        organisation: str,
        name: str,
        *,
        description: str = "",
        topics: tuple[str, ...] = (),
        permission: Permission | None = "READ",
        archived: bool = False,
        branch: str = "main",
    ) -> None:
        """Add a repository to an organisation; its head is the commit last published to it.

        Its README and generated skill, as ``organisation_repositories`` returns them, are the
        ``README.md`` and ``.agents/skills/graftkit/SKILL.md`` files of that commit. Until
        something is published to it, it is empty: no default branch and no head.

        Parameters
        ----------
        organisation
            The organisation's login.
        name
            The repository's name, without the organisation.
        description
            GitHub's description of it. Default: none.
        topics
            Its GitHub topics. Default: none.
        permission
            The caller's access to it, None when GitHub does not say. Default: ``READ``.
        archived
            Whether it is archived. Default: no.
        branch
            Its default branch, once something is published. Default: ``main``.
        """
        self.organisations.setdefault(organisation, {})[name] = Repository(
            name=name,
            description=description,
            topics=topics,
            permission=permission,
            archived=archived,
            branch=branch,
            commit=None,
        )

    def latest_release(self, repository: str) -> str:
        """Return the last tag published for a repository.

        Parameters
        ----------
        repository
            ``owner/name``.

        Returns
        -------
        The tag.

        Raises
        ------
        CliError
            If nothing was published for the repository.
        """
        if repository not in self.latest:
            raise CliError(f"{repository} has no release; name a tag with --to.")
        return self.latest[repository]

    def resolve(self, repository: str, tag: str) -> str:
        """Return the commit a tag points to.

        Parameters
        ----------
        repository
            ``owner/name``.
        tag
            The tag.

        Returns
        -------
        The commit.

        Raises
        ------
        CliError
            If the tag was never published, as ``gh`` reports an unknown tag.
        """
        try:
            return self.tags[repository][tag]
        except KeyError:
            raise CliError(f"`gh api repos/{repository}/commits/{tag}` failed: HTTP 404.") from None

    def files(self, repository: str, commit: str, folders: Iterable[str]) -> dict[str, bytes]:
        """Return the files under some folders at a commit.

        Parameters
        ----------
        repository
            ``owner/name``.
        commit
            A commit ``publish`` returned.
        folders
            The folders to return; ``""`` means the root files only.

        Returns
        -------
        The files by path from the repository root.

        Raises
        ------
        CliError
            If the commit was never published, as ``gh`` reports an unknown commit.
        """
        if commit not in self.commits:
            raise CliError(f"`gh api repos/{repository}/tarball/{commit}` failed: HTTP 404.")

        return select_files(self.commits[commit], folders)

    def organisation_repositories(
        self, organisation: str, *, files: bool
    ) -> tuple[RepositorySnapshot, ...]:
        """Return an organisation's repositories, by name, at the commit last published.

        Parameters
        ----------
        organisation
            The organisation's login.
        files
            Whether to read each one's README and generated skill; None for both otherwise.

        Returns
        -------
        Its repositories, sorted by name.

        Raises
        ------
        CliError
            If no repository was added to it, as ``gh`` reports an unknown organisation.
        """
        if organisation not in self.organisations:
            raise CliError(unseen_organisation(organisation))
        found: list[RepositorySnapshot] = []
        for name, added in sorted(self.organisations[organisation].items()):
            full = f"{organisation}/{name}"
            if full not in self.latest:
                empty = added.replaced(branch=None)
                found.append(RepositorySnapshot(repository=empty, readme=None, skill=None))
                continue
            head = self.tags[full][self.latest[full]]
            published = self.commits[head] if files else {}
            readme, skill = (published.get(path) for path in (README_FILE, GENERATED_SKILL_FILE))
            found.append(
                RepositorySnapshot(
                    repository=added.replaced(commit=head),
                    readme=readme.decode() if readme is not None else None,
                    skill=skill.decode() if skill is not None else None,
                )
            )
        return tuple(found)

    def search_code(
        self, organisation: str, query: str, repository: str | None, limit: int
    ) -> tuple[CodeMatch, ...]:
        """Return the files of an organisation's repositories that contain a text.

        Searches the files last published to each repository added with ``add_repository``,
        ignoring case; each line holding the text is a fragment.

        Parameters
        ----------
        organisation
            The organisation's login.
        query
            The text to find.
        repository
            Only this repository, by name; None for all of them.
        limit
            The most files to return.

        Returns
        -------
        The matching files, by repository and path.
        """
        found: list[CodeMatch] = []
        for snapshot in self.organisation_repositories(organisation, files=False):
            seen = snapshot.repository
            if repository not in (None, seen.name) or seen.commit is None:
                continue
            for path, data in sorted(self.commits[seen.commit].items()):
                lines = [
                    line
                    for line in data.decode(errors="replace").splitlines()
                    if query.lower() in line.lower()
                ]
                if lines:
                    found.append(
                        CodeMatch(
                            repository=seen.name,
                            path=path,
                            url=f"https://github.com/{organisation}/{seen.name}/blob/"
                            f"{seen.commit}/{path}",
                            fragments=tuple(lines),
                        )
                    )
        return tuple(found[:limit])


class FakeClone(FrozenModel):
    """A clone ``FakeGit`` made: where it came from and the state a test gives it."""

    repository: str = Field(description="``owner/name``, as cloned.")
    origin: str | None = Field(description="Its ``origin`` URL; None for no origin.")
    branch: str = Field(default="main", description="The branch it has checked out.")
    config: dict[str, str] = Field(
        default_factory=dict, description="The config it was cloned with."
    )
    clean: bool = Field(default=True, description="Whether it has no changes.")
    behind: bool = Field(
        default=False, description="Whether its remote has commits it lacks, so it fast-forwards."
    )
    diverged: bool = Field(
        default=False, description="Whether it has commits of its own, so it cannot fast-forward."
    )


class PullRequest(FrozenModel):
    """A pull request ``FakeGit`` opened."""

    target: str = Field(
        description="``owner/name`` for ``propose``; the checkout for ``propose_here``."
    )
    branch: str = Field(description="The branch proposed.")
    title: str = Field(description="Its title.")
    body: str = Field(description="Its description.")
    url: str = Field(description="The URL returned for it.")


class FakeGit:
    """An in-memory ``Git``: clones are folders it creates, pull requests are recorded.

    Attributes
    ----------
    clones
        Each clone it made, by folder; replace one to change its state, e.g. ``clean=False``.
    unreachable
        Repositories whose clone fails, as ``gh`` reports a repository it cannot see.
    permission
        The person's access to every repository; below ``WRITE``, proposing fails.
    content
        The folder ``propose`` applies a change to, standing in for a fresh clone.
    opened
        Every pull request opened, in order.

    Methods
    -------
    clone
        Create a folder holding ``.git`` and record the clone.
    origin
        Return a clone's origin URL.
    branch
        Return a clone's branch.
    is_clean
        Whether a clone has no changes.
    fast_forward
        Fast-forward a clone that is behind.
    propose
        Apply a change to ``content`` and record the pull request.
    propose_here
        Run a change in a checkout and record the pull request.
    """

    def __init__(self) -> None:
        self.clones: dict[Path, FakeClone] = {}
        self.unreachable: set[str] = set()
        self.permission: Permission = "WRITE"
        self.content: Path | None = None
        self.opened: list[PullRequest] = []

    def clone(self, repository: str, folder: Path, config: Mapping[str, str]) -> None:
        """Create a folder holding ``.git`` and record the clone.

        Parameters
        ----------
        repository
            ``owner/name``.
        folder
            The new clone's folder; it must not exist.
        config
            The git config the clone is made with.

        Raises
        ------
        CliError
            If the repository is unreachable or the folder exists, as ``gh`` reports it.
        """
        if repository in self.unreachable:
            raise CliError(
                f"`gh repo clone` failed: Could not resolve to a Repository {repository}."
            )
        if folder.exists():
            raise CliError(f"`gh repo clone` failed: destination path '{folder}' already exists.")
        (folder / ".git").mkdir(parents=True)
        origin = f"https://github.com/{repository}.git"
        self.clones[folder.absolute()] = FakeClone(
            repository=repository, origin=origin, config=dict(config)
        )

    def origin(self, folder: Path) -> str | None:
        """Return a clone's origin URL.

        Parameters
        ----------
        folder
            The clone.

        Returns
        -------
        Its ``origin``, or None if it has none.
        """
        return self._clone(folder).origin

    def branch(self, folder: Path) -> str:
        """Return a clone's branch.

        Parameters
        ----------
        folder
            The clone.

        Returns
        -------
        The branch it has checked out.
        """
        return self._clone(folder).branch

    def is_clean(self, folder: Path) -> bool:
        """Whether a clone has no changes.

        Parameters
        ----------
        folder
            The clone.

        Returns
        -------
        Its ``clean`` state.
        """
        return self._clone(folder).clean

    def fast_forward(self, folder: Path) -> bool:
        """Fast-forward a clone that is behind.

        Parameters
        ----------
        folder
            The clone.

        Returns
        -------
        Whether it moved: it was behind, and no longer is.

        Raises
        ------
        CliError
            If it diverged, as ``git pull --ff-only`` reports it.
        """
        clone = self._clone(folder)
        if clone.diverged:
            raise CliError("`git pull` failed: fatal: Not possible to fast-forward, aborting.")
        self.clones[folder.absolute()] = clone.replaced(behind=False)
        return clone.behind

    def propose(
        self, repository: str, branch: str, title: str, body: str, change: Callable[[Path], None]
    ) -> str:
        """Apply a change to ``content`` and record the pull request.

        Parameters
        ----------
        repository
            ``owner/name``.
        branch
            The branch to propose.
        title
            The pull request's title.
        body
            Its description.
        change
            Writes the change into the folder it is given.

        Returns
        -------
        The pull request's URL.

        Raises
        ------
        CliError
            If ``permission`` is below ``WRITE``, before anything is changed.
        AssertionError
            If ``content`` is not set.
        """
        refuse_unless_writer(self.permission, repository)
        if self.content is None:
            raise AssertionError("set FakeGit.content to the folder a change applies to")
        change(self.content)
        return self._open(repository, branch, title, body)

    def propose_here(
        self, root: Path, branch: str, title: str, body: str, apply: Callable[[], None]
    ) -> str:
        """Run a change in a checkout and record the pull request.

        Parameters
        ----------
        root
            The checkout.
        branch
            The branch to propose.
        title
            The pull request's title.
        body
            Its description.
        apply
            Makes the change in the checkout.

        Returns
        -------
        The pull request's URL.

        Raises
        ------
        CliError
            If ``permission`` is below ``WRITE``, before anything is changed.
        """
        refuse_unless_writer(self.permission, str(root))
        apply()
        return self._open(str(root), branch, title, body)

    def _clone(self, folder: Path) -> FakeClone:
        """Return the clone in a folder, or fail as git does outside a repository."""
        if folder.absolute() not in self.clones:
            raise CliError("`git status` failed: fatal: not a git repository.")
        return self.clones[folder.absolute()]

    def _open(self, target: str, branch: str, title: str, body: str) -> str:
        """Record a pull request and return its URL."""
        url = f"https://github.com/example/repository/pull/{len(self.opened) + 1}"
        self.opened.append(
            PullRequest(target=target, branch=branch, title=title, body=body, url=url)
        )
        return url

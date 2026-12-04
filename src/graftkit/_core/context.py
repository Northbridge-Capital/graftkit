"""What the core knows about the place it runs in, before any command runs."""

from __future__ import annotations

from pathlib import Path

from cli_interview_kit import CliError, Command
from pydantic import ConfigDict, Field

from graftkit._core.extension import Extension, extension_commands, load_extension
from graftkit._core.git import Git, GitCLI
from graftkit._core.github import Fetcher, GitHubCLI
from graftkit._core.identity import CONFIG_FILE
from graftkit._core.models import FrozenModel
from graftkit._core.project import ENTRY_POINT_GROUP, PROJECT_FILE
from graftkit._core.root import Repo
from graftkit._core.settings import Settings, load_settings


# A broken config or extension is recorded, never raised: the core and `doctor` must still run.
class Context(FrozenModel):
    """The root, its extension and its commands, or why they could not be loaded."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    root: Path | None = Field(description="The root found, or None outside any repository.")
    repo: Repo | None = Field(default=None, description="The root, loaded, if it loads.")
    extension: Extension | None = Field(default=None, description="The root's extension.")
    commands: tuple[Command, ...] = Field(default=(), description="The extension's commands.")
    github: Fetcher = Field(description="Read access to GitHub, `gh` unless replaced.")
    git: Git = Field(
        description="Changes checkouts and opens pull requests, `git` and `gh` unless replaced."
    )
    problems: tuple[str, ...] = Field(
        default=(), description="Why the configuration or the extension could not be loaded."
    )

    @classmethod
    def load(
        cls,
        root: Path | None,
        github: Fetcher | None = None,
        git: Git | None = None,
        extension: Extension | None = None,
    ) -> Context:
        """Load a root and its extension (or use ``extension``), recording failures as problems."""
        base = cls(
            root=root,
            github=github if github is not None else GitHubCLI(),
            git=git if git is not None else GitCLI(),
        )
        if root is None:
            return base
        try:
            repo = Repo.load(root)
        except CliError as error:
            return base.replaced(problems=(str(error),))
        found = base.replaced(root=repo.root, repo=repo)
        try:
            if extension is None:
                if repo.extension is None:
                    return (
                        found
                        if repo.config.cli.core is not None
                        else found.replaced(problems=(_no_core(repo.root),))
                    )
                extension = load_extension(repo.extension)
            commands = extension_commands(extension, repo)
        except CliError as error:
            return found.replaced(problems=(str(error),))
        return found.replaced(extension=extension, commands=commands)

    @property
    def extension_name(self) -> str:
        """The name shown for the extension: the declaring project's, else ``extension``."""
        declared = self.repo.extension if self.repo is not None else None
        return declared.project if declared is not None else "extension"

    # Read when a command needs them, so an invalid setting fails that command, once.
    @property
    def settings(self) -> Settings:
        """The settings in force: the root's, or every layer but a root's outside one."""
        return self.repo.settings if self.repo is not None else load_settings().settings

    def require_repo(self) -> Repo:
        """Return the loaded root, or fail saying why there is none."""
        if self.repo is not None:
            return self.repo
        if self.root is None:
            raise CliError(f"Run this inside a repository with a {CONFIG_FILE}.")
        raise CliError(" ".join(self.problems))


def _no_core(root: Path) -> str:
    """Say that a root runs no pinned core, and the two ways to give it one."""
    return (
        f'{root / CONFIG_FILE} pins no core: set [cli] core = "<version>", or declare an '
        f'extension in {PROJECT_FILE} under [project.entry-points."{ENTRY_POINT_GROUP}"].'
    )

"""What the core knows about the place it runs in, before any command runs."""

from __future__ import annotations

from pathlib import Path
from typing import cast

from cli_interview_kit import CliError, Command
from pydantic import BaseModel, ConfigDict, Field

from graftkit.extension import Extension, extension_commands, load_extension
from graftkit.identity import CONFIG_FILE
from graftkit.root import Repo
from graftkit.settings import Settings, load_settings
from graftkit.skills.fetch import Fetcher, GitHubCLI
from graftkit.skills.publish import GhPublisher, Publisher


# A broken ``graftkit.toml`` or extension does not stop the core: its commands, and ``doctor`` in
# particular, still run and report the problem.
class Context(BaseModel):
    """The root, its extension and its commands, or why they could not be loaded."""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    root: Path | None = Field(description="The root found, or None outside any repository.")
    repo: Repo | None = Field(default=None, description="The root, loaded, if it loads.")
    extension: Extension | None = Field(default=None, description="The root's extension.")
    commands: tuple[Command, ...] = Field(default=(), description="The extension's commands.")
    settings: Settings = Field(
        default_factory=Settings, description="The settings in force, with or without a root."
    )
    github: Fetcher = Field(description="Read access to GitHub, `gh` unless replaced.")
    publisher: Publisher = Field(description="Opens pull requests, `git` and `gh` unless replaced.")
    problems: tuple[str, ...] = Field(
        default=(), description="Why the configuration or the extension could not be loaded."
    )

    @classmethod
    def load(
        cls,
        root: Path | None,
        github: Fetcher | None = None,
        publisher: Publisher | None = None,
        extension: Extension | None = None,
    ) -> Context:
        """Load a root and its extension (or use ``extension``), recording failures as problems."""
        base = cls(
            root=root,
            github=github if github is not None else GitHubCLI(),
            publisher=publisher if publisher is not None else GhPublisher(),
        )
        if root is None:
            try:
                return base.model_copy(update={"settings": load_settings()})
            except CliError as error:
                return base.model_copy(update={"problems": (str(error),)})
        try:
            repo = Repo.load(root)
        except CliError as error:
            return base.model_copy(update={"problems": (str(error),)})
        found = base.model_copy(update={"root": repo.root, "repo": repo, "settings": repo.settings})
        spec = repo.config.cli.extension
        if extension is None and spec is None:
            return found
        try:
            if extension is None:
                extension = load_extension(cast("str", spec))
            commands = extension_commands(extension, repo)
        except CliError as error:
            return found.model_copy(update={"problems": (str(error),)})
        return found.model_copy(update={"extension": extension, "commands": commands})

    def require_repo(self) -> Repo:
        """Return the loaded root, or fail saying why there is none."""
        if self.repo is not None:
            return self.repo
        if self.root is None:
            raise CliError(f"Run this inside a repository with a {CONFIG_FILE}.")
        raise CliError(" ".join(self.problems))

"""The ``graftkit.toml`` file at a repository root.

``[cli]`` pins the core of a root without an extension; ``[skills]`` which harnesses
the root's agent skills serve and which sources they come from.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path

from cli_interview_kit import CliError
from pydantic import (
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from graftkit._core import identity
from graftkit._core.errors import one_line
from graftkit._core.models import FrozenModel
from graftkit._core.patterns import NAME, QUALIFIED, TAG, VERSION
from graftkit._core.settings import Settings
from graftkit._core.skills.harness import HarnessName
from graftkit._core.tomlfile import read_toml

SHARED = "shared"
"""The source name of the content repository: shared skills, bundles and the allow-list."""


class CliConfig(FrozenModel):
    """The ``[cli]`` table: the core version a root without an extension runs."""

    core: str | None = Field(
        default=None,
        pattern=VERSION,
        description=(
            "The exact core version on PyPI (``0.1.0``), for a root without an extension. An "
            "extension root's core is its own ``graftkit`` dependency, locked in ``uv.lock``."
        ),
    )

    # Its own message, so a repository moving to 0.5.0 learns the migration from the error.
    @model_validator(mode="before")
    @classmethod
    def _no_extension_key(cls, data: object) -> object:
        """Refuse the removed ``extension`` key, saying what replaces it."""
        if isinstance(data, dict) and "extension" in data:
            raise ValueError(
                "`extension` is gone: the root's pyproject.toml entry point in "
                f'[project.entry-points."{identity.CLI_NAME}.extensions"] declares the '
                "extension; remove the key"
            )
        return data


class SharedSource(FrozenModel):
    """``[skills.sources.shared]``: shared skills and bundles from the content repository."""

    version: str = Field(pattern=TAG, description="The content release tag.")
    bundles: tuple[str, ...] = Field(default=(), description="The bundles to install.")
    skills: tuple[str, ...] = Field(
        default=(), description="Shared skills to install besides the bundles."
    )
    exclude: tuple[str, ...] = Field(
        default=(),
        description=(
            "Bundled skills to leave out: a shared skill by name, a vendor skill as "
            "``vendor/skill``."
        ),
    )

    @model_validator(mode="after")
    def _names(self) -> SharedSource:
        """Require valid names."""
        _check_names(self.bundles, NAME, "bundles")
        _check_names(self.skills, NAME, "skills")
        _check_names(self.exclude, QUALIFIED, "exclude")
        return self


class VendorSource(FrozenModel):
    """``[skills.sources.<vendor>]``: skills from an allow-listed vendor, or a version override."""

    version: str = Field(pattern=TAG, description="The vendor's release tag.")
    skills: tuple[str, ...] = Field(
        default=(),
        description=(
            "The vendor's skills to install, or ``*`` for all. Empty only overrides the version "
            "of the vendor's bundled skills."
        ),
    )
    exclude: tuple[str, ...] = Field(default=(), description="Skills ``*`` leaves out.")

    @model_validator(mode="after")
    def _names(self) -> VendorSource:
        """Require valid names, and ``*`` alone."""
        if "*" in self.skills and len(self.skills) > 1:
            raise ValueError("`*` must be the only entry of `skills`")
        _check_names([s for s in self.skills if s != "*"], NAME, "skills")
        _check_names(self.exclude, NAME, "exclude")
        if self.exclude and self.skills != ("*",):
            raise ValueError('`exclude` needs `skills = ["*"]`')
        return self


def _check_names(names: Iterable[str], pattern: str, field: str) -> None:
    """Reject names that do not match a pattern, or repeat."""
    names = list(names)
    if bad := [name for name in names if not re.fullmatch(pattern, name)]:
        raise ValueError(f"`{field}` has invalid names: {', '.join(bad)}")
    if len(set(names)) != len(names):
        raise ValueError(f"`{field}` lists a name twice")


class SkillsConfig(FrozenModel):
    """The ``[skills]`` table: which harnesses the root's skills serve, and where they come from."""

    harnesses: tuple[HarnessName, ...] = Field(
        default=(), description="The coding-agent harnesses that must see every skill."
    )
    sources: dict[str, SharedSource | VendorSource] = Field(
        default_factory=dict,
        description="Skill sources by name: `shared`, and allow-listed vendors.",
    )

    @field_validator("sources", mode="before")
    @classmethod
    def _source_types(cls, value: object) -> object:
        """Read `shared` as the content source and every other name as a vendor."""
        if not isinstance(value, dict):
            return value
        return {
            name: (SharedSource if name == SHARED else VendorSource).model_validate(table)
            for name, table in value.items()
        }

    @model_validator(mode="after")
    def _consistent(self) -> SkillsConfig:
        """Reject a repeated harness, an invalid source name, and vendors without the shared one."""
        if len(set(self.harnesses)) != len(self.harnesses):
            raise ValueError("list each harness once")
        vendors = [name for name in self.sources if name != SHARED]
        if bad := [name for name in vendors if not re.fullmatch(NAME, name)]:
            raise ValueError(f"invalid source names: {', '.join(bad)}")
        if vendors and SHARED not in self.sources:
            raise ValueError(
                "vendor sources need `[skills.sources.shared]`: its allow-list approves them"
            )
        return self

    @property
    def shared(self) -> SharedSource | None:
        """The content source, if the root uses one."""
        source = self.sources.get(SHARED)
        return source if isinstance(source, SharedSource) else None

    @property
    def vendors(self) -> dict[str, VendorSource]:
        """The vendor sources by name."""
        return {
            name: source
            for name, source in self.sources.items()
            if isinstance(source, VendorSource)
        }


class Config(FrozenModel):
    """The whole ``graftkit.toml``."""

    cli: CliConfig = Field(
        default_factory=CliConfig, description="The core version a root without an extension runs."
    )
    skills: SkillsConfig | None = Field(
        default=None, description="The root's agent skills; None when it manages none."
    )
    settings: Settings = Field(
        default_factory=Settings,
        description="Settings for this root (see graftkit._core.settings).",
    )


def load_config(root: Path) -> Config:
    """Read and validate the configuration of a root."""
    path = root / identity.CONFIG_FILE
    data = read_toml(path)
    try:
        return Config.model_validate(data)
    except ValidationError as error:
        raise CliError(f"{path} is not valid: {one_line(error)}.") from error

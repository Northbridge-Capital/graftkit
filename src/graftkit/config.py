"""The ``graftkit.toml`` file at a repository root.

``[cli]`` says how the root gets its core and its own commands; ``[skills]`` which harnesses
the root's agent skills serve and which sources they come from.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Iterable
from pathlib import Path

from cli_interview_kit import CliError
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from graftkit import identity
from graftkit.errors import one_line
from graftkit.patterns import NAME, QUALIFIED, TAG
from graftkit.settings import Settings
from graftkit.skills.harness import HarnessName

CORE_PATTERN = r"^\d+\.\d+\.\d+$"
SHARED = "shared"
"""The source name of the content repository: shared skills, bundles and the allow-list."""


class _Frozen(BaseModel):
    """Base for the config tables: immutable, unknown keys rejected."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class CliConfig(_Frozen):
    """The ``[cli]`` table: how the root gets its core and its own commands."""

    extension: str | None = Field(
        default=None,
        pattern=NAME,
        description=(
            "The name of the repository's extension: an entry point in the "
            "``graftkit.extensions`` group of the repository's own package, loaded inside "
            "its environment. The core version then comes from the repository's ``uv.lock``."
        ),
    )
    core: str | None = Field(
        default=None,
        pattern=CORE_PATTERN,
        description="The exact core version on PyPI (``0.1.0``), for a root without an extension.",
    )

    @model_validator(mode="after")
    def _one_of(self) -> CliConfig:
        """Require exactly one of ``extension`` and ``core``."""
        if (self.extension is None) == (self.core is None):
            raise ValueError("set exactly one of `extension` and `core`")
        return self


class SharedSource(_Frozen):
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


class VendorSource(_Frozen):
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


class SkillsConfig(_Frozen):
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
            for name, table in value.items()  # pyright: ignore[reportUnknownVariableType]
        }

    @model_validator(mode="after")
    def _unique(self) -> SkillsConfig:
        """Reject a harness listed twice, and vendors without the allow-list."""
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


class Config(_Frozen):
    """The whole ``graftkit.toml``."""

    cli: CliConfig = Field(description="How the root gets its core and its own commands.")
    skills: SkillsConfig | None = Field(
        default=None, description="The root's agent skills; None when it manages none."
    )
    settings: Settings = Field(
        default_factory=Settings,
        description="Settings for this root (see graftkit.settings).",
    )


def load_config(root: Path) -> Config:
    """Read and validate the configuration of a root."""
    path = root / identity.CONFIG_FILE
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise CliError(f"Cannot read {path}: {error.strerror}.") from error
    except tomllib.TOMLDecodeError as error:
        raise CliError(f"{path} is not valid TOML: {error}.") from error
    try:
        return Config.model_validate(data)
    except ValidationError as error:
        raise CliError(f"{path} is not valid: {one_line(error)}.") from error

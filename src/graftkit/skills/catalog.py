"""A release of the content repository (agent-skills), as the CLI reads it.

The release holds the shared skills (``skills/<name>/``), the bundles, the allow-list of
vendors with the version pinned for each vendor a bundle uses, and ``vendors.lock``: the
commit and per-skill content hashes those pins were reviewed at.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Mapping

from cli_interview_kit import CliError
from packaging.specifiers import InvalidSpecifier, SpecifierSet
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from graftkit.errors import one_line
from graftkit.patterns import NAME, QUALIFIED, REPOSITORY, TAG
from graftkit.skills.spec import SKILL_FILE

MANIFEST_FILE = "graftkit-content.toml"
BUNDLES_FILE = "bundles.toml"
VENDORS_FILE = "vendors.toml"
VENDORS_LOCK_FILE = "vendors.lock"
SKILLS_DIR = "skills"
ROOT_FILES = (MANIFEST_FILE, BUNDLES_FILE, VENDORS_FILE, VENDORS_LOCK_FILE)
SCHEMA = 1
REVIEWED_FORMAT = 1


class _Frozen(BaseModel):
    """Base for the release files: immutable, unknown keys rejected."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class Manifest(_Frozen):
    """``graftkit-content.toml``: what a release needs from the CLI reading it."""

    schema_: int = Field(alias="schema", description="The content format version.")
    requires_core: str = Field(description="The core versions that can read this release.")


class Bundle(_Frozen):
    """One bundle: shared skills by name, vendor skills as ``vendor/skill``."""

    skills: tuple[str, ...] = Field(description="The bundle's skills.")

    @model_validator(mode="after")
    def _names(self) -> Bundle:
        """Require valid, qualified-or-plain skill names."""
        if bad := [s for s in self.skills if not re.fullmatch(QUALIFIED, s)]:
            raise ValueError(f"invalid skill names: {', '.join(bad)}")
        return self


class Vendor(_Frozen):
    """One allow-listed vendor."""

    repository: str = Field(pattern=REPOSITORY, description="``owner/name``.")
    skills_path: str = Field(
        default="skills", description="The folder searched for its skills, at any depth."
    )
    version: str | None = Field(
        default=None,
        pattern=TAG,
        description="The reviewed release, required once a bundle uses the vendor.",
    )
    description: str = Field(default="", description="What the vendor provides.")


class ReviewedVendor(_Frozen):
    """What ``vendors.lock`` records for one pinned vendor."""

    repository: str = Field(description="``owner/name``.")
    tag: str = Field(description="The reviewed release tag.")
    commit: str = Field(description="The commit the tag pointed to when reviewed.")
    skills: dict[str, str] = Field(description="Content hash of each reviewed skill.")


class BundlesFile(_Frozen):
    """``bundles.toml``."""

    bundles: dict[str, Bundle] = Field(default_factory=dict, description="Bundles by name.")


class VendorsFile(_Frozen):
    """``vendors.toml``."""

    vendors: dict[str, Vendor] = Field(default_factory=dict, description="Vendors by name.")


class ReviewedFile(_Frozen):
    """``vendors.lock``."""

    lock_version: int = Field(description="The format version; required.")
    vendors: dict[str, ReviewedVendor] = Field(
        default_factory=dict, description="Reviewed pins by vendor name."
    )


class Catalog(_Frozen):
    """One content release."""

    tag: str = Field(description="The release tag.")
    commit: str = Field(description="The commit of the release.")
    repository: str = Field(description="The content repository.")
    shared: dict[str, dict[str, bytes]] = Field(description="Shared skills' files by name.")
    bundles: dict[str, Bundle] = Field(description="Bundles by name.")
    vendors: dict[str, Vendor] = Field(description="The allow-list by vendor name.")
    reviewed: dict[str, ReviewedVendor] = Field(description="``vendors.lock`` by vendor name.")


def parse_catalog(
    repository: str, tag: str, commit: str, files: Mapping[str, bytes], core_version: str
) -> Catalog:
    """Read a content release from its files and check it is consistent."""
    where = f"{repository} {tag}"
    manifest = Manifest.model_validate(_toml(files, MANIFEST_FILE, where))
    if manifest.schema_ != SCHEMA:
        raise CliError(f"{where} uses content schema {manifest.schema_}; this CLI reads {SCHEMA}.")
    try:
        accepted = SpecifierSet(manifest.requires_core)
    except InvalidSpecifier as error:
        raise CliError(f"{where} has an invalid requires_core: {error}.") from error
    if core_version not in accepted:
        raise CliError(
            f"{where} needs graftkit {manifest.requires_core}; this is {core_version}. "
            "Upgrade the core this root pins."
        )
    try:
        bundles = BundlesFile.model_validate(_toml(files, BUNDLES_FILE, where)).bundles
        vendors = VendorsFile.model_validate(_toml(files, VENDORS_FILE, where)).vendors
        # A release whose bundles hold no vendor skills needs no vendors.lock at all.
        reviewed_file = (
            ReviewedFile.model_validate_json(files[VENDORS_LOCK_FILE])
            if VENDORS_LOCK_FILE in files
            else ReviewedFile(lock_version=REVIEWED_FORMAT, vendors={})
        )
    except ValidationError as error:
        raise CliError(f"{where} is not a valid content release: {one_line(error)}.") from error
    if reviewed_file.lock_version != REVIEWED_FORMAT:
        raise CliError(
            f"{where}: {VENDORS_LOCK_FILE} has format {reviewed_file.lock_version}; "
            f"this CLI reads {REVIEWED_FORMAT}."
        )
    reviewed = reviewed_file.vendors
    shared: dict[str, dict[str, bytes]] = {}
    for path, data in files.items():
        parts = path.split("/")
        if len(parts) >= 3 and parts[0] == SKILLS_DIR:
            shared.setdefault(parts[1], {})["/".join(parts[2:])] = data
    catalog = Catalog(
        tag=tag,
        commit=commit,
        repository=repository,
        shared={name: skill for name, skill in shared.items() if SKILL_FILE in skill},
        bundles=bundles,
        vendors=vendors,
        reviewed=reviewed,
    )
    _check_consistent(catalog, where)
    return catalog


def _toml(files: Mapping[str, bytes], name: str, where: str) -> dict[str, object]:
    """Parse one of the release's TOML files; a missing optional one is empty."""
    if name not in files:
        if name == MANIFEST_FILE:
            raise CliError(f"{where} has no {MANIFEST_FILE}; is it a content repository?")
        return {}
    try:
        return tomllib.loads(files[name].decode())
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise CliError(f"{where}: {name} is not valid TOML: {error}.") from error


def _check_consistent(catalog: Catalog, where: str) -> None:
    """Require every bundle entry to exist and every bundled vendor to be pinned and reviewed."""
    problems: list[str] = []
    for bundle_name, bundle in catalog.bundles.items():
        for entry in bundle.skills:
            vendor_name, _, skill = entry.rpartition("/")
            if not vendor_name:
                if skill not in catalog.shared:
                    problems.append(f"bundle {bundle_name}: no shared skill `{skill}`")
                continue
            vendor = catalog.vendors.get(vendor_name)
            reviewed = catalog.reviewed.get(vendor_name)
            if vendor is None:
                problems.append(f"bundle {bundle_name}: `{vendor_name}` is not allow-listed")
            elif vendor.version is None:
                problems.append(f"bundle {bundle_name}: vendor `{vendor_name}` has no version")
            elif reviewed is None or reviewed.tag != vendor.version:
                problems.append(
                    f"{VENDORS_LOCK_FILE} does not record {vendor_name} {vendor.version}"
                )
            elif skill not in reviewed.skills:
                problems.append(f"{VENDORS_LOCK_FILE} does not record {entry}")
    for name in catalog.vendors:
        if not re.fullmatch(NAME, name):
            problems.append(f"invalid vendor name `{name}`")
    if problems:
        raise CliError(f"{where} is not a consistent content release: {'; '.join(problems)}.")

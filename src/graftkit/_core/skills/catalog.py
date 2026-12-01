"""A release of the content repository, as the CLI reads it.

Shared skills, bundles, the vendor allow-list, and ``vendors.lock`` with the reviewed pins.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Iterable, Mapping

from cli_interview_kit import CliError
from packaging.specifiers import InvalidSpecifier, SpecifierSet
from pydantic import Field, ValidationError, model_validator

from graftkit._core.errors import one_line
from graftkit._core.models import FrozenModel
from graftkit._core.patterns import NAME, QUALIFIED, REPOSITORY, TAG
from graftkit._core.skills.spec import SKILL_FILE, is_valid_name

MANIFEST_FILE = "graftkit-content.toml"
BUNDLES_FILE = "bundles.toml"
VENDORS_FILE = "vendors.toml"
VENDORS_LOCK_FILE = "vendors.lock"
SKILLS_DIR = "skills"
ROOT_FILES = (MANIFEST_FILE, BUNDLES_FILE, VENDORS_FILE, VENDORS_LOCK_FILE)
SCHEMA = 1
REVIEWED_FORMAT = 1


class Manifest(FrozenModel):
    """``graftkit-content.toml``: what a release needs from the CLI reading it."""

    schema_: int = Field(alias="schema", description="The content format version.")
    requires_core: str = Field(description="The core versions that can read this release.")


class Bundle(FrozenModel):
    """One bundle: shared skills by name, vendor skills as ``vendor/skill``."""

    skills: tuple[str, ...] = Field(description="The bundle's skills.")

    @model_validator(mode="after")
    def _names(self) -> Bundle:
        """Require valid, qualified-or-plain skill names."""
        if bad := [s for s in self.skills if not re.fullmatch(QUALIFIED, s)]:
            raise ValueError(f"invalid skill names: {', '.join(bad)}")
        return self


class Vendor(FrozenModel):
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


class ReviewedVendor(FrozenModel):
    """What ``vendors.lock`` records for one pinned vendor."""

    repository: str = Field(description="``owner/name``.")
    tag: str = Field(description="The reviewed release tag.")
    commit: str = Field(description="The commit the tag pointed to when reviewed.")
    skills: dict[str, str] = Field(description="Content hash of each reviewed skill.")


class BundlesFile(FrozenModel):
    """``bundles.toml``."""

    bundles: dict[str, Bundle] = Field(default_factory=dict, description="Bundles by name.")


class VendorsFile(FrozenModel):
    """``vendors.toml``."""

    vendors: dict[str, Vendor] = Field(default_factory=dict, description="Vendors by name.")


class ReviewedFile(FrozenModel):
    """``vendors.lock``."""

    lock_version: int = Field(description="The format version; required.")
    vendors: dict[str, ReviewedVendor] = Field(
        default_factory=dict, description="Reviewed pins by vendor name."
    )


class Catalog(FrozenModel):
    """One content release."""

    tag: str = Field(description="The release tag.")
    commit: str = Field(description="The commit of the release.")
    repository: str = Field(description="The content repository.")
    shared: dict[str, dict[str, bytes]] = Field(description="Shared skills' files by name.")
    bundles: dict[str, Bundle] = Field(description="Bundles by name.")
    vendors: dict[str, Vendor] = Field(description="The allow-list by vendor name.")
    reviewed: dict[str, ReviewedVendor] = Field(description="``vendors.lock`` by vendor name.")

    def vendor(self, name: str) -> Vendor:
        """Return an allow-listed vendor, or fail naming the allow-list."""
        if name not in self.vendors:
            raise CliError(
                f"Vendor `{name}` is not on the allow-list of {self.repository} {self.tag}. "
                f"Allow-listed: {', '.join(sorted(self.vendors)) or 'none'}."
            )
        return self.vendors[name]

    def bundled_version(self, name: str) -> str:
        """Return the version the release pins for a vendor its bundles use, or fail."""
        version = self.vendor(name).version
        if version is None:
            raise CliError(f"{self.repository} {self.tag} pins no version for vendor `{name}`.")
        return version


def vendor_skills(entries: Iterable[str]) -> dict[str, set[str]]:
    """Return the ``vendor/skill`` entries of bundles as each vendor's skills."""
    by_vendor: dict[str, set[str]] = {}
    for entry in entries:
        vendor, _, skill = entry.rpartition("/")
        if vendor:
            by_vendor.setdefault(vendor, set()).add(skill)
    return by_vendor


def parse_listing(
    files: Mapping[str, bytes], where: str
) -> tuple[dict[str, Bundle], dict[str, Vendor]]:
    """Read a release's bundles and allow-list."""
    try:
        bundles = BundlesFile.model_validate(read_toml(files, BUNDLES_FILE, where)).bundles
        vendors = VendorsFile.model_validate(read_toml(files, VENDORS_FILE, where)).vendors
    except ValidationError as error:
        raise CliError(f"{where} is not a valid content release: {one_line(error)}.") from error
    return bundles, vendors


def parse_catalog(
    repository: str, tag: str, commit: str, files: Mapping[str, bytes], core_version: str
) -> Catalog:
    """Read a content release from its files and check it is consistent."""
    where = f"{repository} {tag}"
    manifest = Manifest.model_validate(read_toml(files, MANIFEST_FILE, where))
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
    bundles, vendors = parse_listing(files, where)
    try:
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


def read_toml(files: Mapping[str, bytes], name: str, where: str) -> dict[str, object]:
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
    for name in catalog.shared:
        if not is_valid_name(name):
            problems.append(f"invalid shared skill name `{name}`")
    if problems:
        raise CliError(f"{where} is not a consistent content release: {'; '.join(problems)}.")

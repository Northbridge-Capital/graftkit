"""Turning a root's ``[skills.sources]`` into the exact skills it should hold, writing nothing.

Bundled vendor skills must match the content release's ``vendors.lock``, or resolution fails.
"""

from __future__ import annotations

import difflib
from collections.abc import Iterable

from cli_interview_kit import CliError
from pydantic import Field

from graftkit._core.config import SHARED, SharedSource, SkillsConfig, VendorSource
from graftkit._core.identity import CLI_NAME
from graftkit._core.models import FrozenModel
from graftkit._core.settings import Settings
from graftkit._core.skills.catalog import SKILLS_DIR, Catalog, Vendor, parse_catalog, vendor_skills
from graftkit._core.skills.content import content_hash
from graftkit._core.skills.fetch import Fetcher
from graftkit._core.skills.generate import GENERATED_SKILL
from graftkit._core.skills.lock import Lock, LockedSource, fingerprint
from graftkit._core.skills.spec import SKILL_FILE, is_valid_name

LICENSES_DIR = ".agents/licenses"
"""Where each vendor's license_files files are kept, one folder per vendor."""
LICENSE_PREFIXES = ("LICENSE", "LICENCE", "NOTICE", "COPYING")


class Wanted(FrozenModel):
    """One skill a root should hold, with its files."""

    source: str = Field(description="The source that provides it.")
    files: dict[str, bytes] = Field(description="Its files by path relative to its folder.")
    hash: str = Field(description="The content hash of its files.")


class Resolution(FrozenModel):
    """Everything the sources say a root should hold."""

    skills: dict[str, Wanted] = Field(description="Wanted skills by name.")
    licenses: dict[str, dict[str, bytes]] = Field(description="License files by vendor name.")
    lock: Lock = Field(description="The lock recording this resolution.")


def resolve(
    skills: SkillsConfig, fetcher: Fetcher, core_version: str, settings: Settings
) -> Resolution:
    """Resolve a root's skill sources."""
    inputs = fingerprint(skills)
    source = skills.shared
    if source is None:
        return Resolution(skills={}, licenses={}, lock=Lock(inputs=inputs, sources={}))
    catalog = load_catalog(source, fetcher, core_version, settings)
    wanted: dict[str, Wanted] = {}
    locked: dict[str, LockedSource] = {}
    shared, bundled = _shared_selection(source, catalog)
    for name in sorted(shared):
        shared_files = catalog.shared[name]
        wanted[name] = Wanted(source=SHARED, files=shared_files, hash=content_hash(shared_files))
    locked[SHARED] = LockedSource(
        repository=catalog.repository,
        tag=catalog.tag,
        commit=catalog.commit,
        skills={name: wanted[name].hash for name in sorted(shared)},
    )
    licenses: dict[str, dict[str, bytes]] = {}
    # Sequential downloads: a root pins a few vendors, each fetched once per commit and cached.
    for vendor_name in sorted(set(bundled) | set(skills.vendors)):
        entry, files, license_files = _vendor(
            vendor_name,
            catalog,
            skills.vendors.get(vendor_name),
            bundled.get(vendor_name, set()),
            fetcher,
        )
        if not entry.skills:
            continue
        for name, skill_files in files.items():
            if name in wanted:
                raise CliError(
                    f"Skill `{name}` comes from both `{wanted[name].source}` and "
                    f"`{vendor_name}`; exclude one of them."
                )
            wanted[name] = Wanted(source=vendor_name, files=skill_files, hash=entry.skills[name])
        locked[vendor_name] = entry
        licenses[vendor_name] = license_files
    if GENERATED_SKILL in wanted:
        raise CliError(
            f"`{wanted[GENERATED_SKILL].source}` provides a skill named `{GENERATED_SKILL}`, the "
            f"name of the skill {CLI_NAME} generates; exclude it."
        )
    return Resolution(skills=wanted, licenses=licenses, lock=Lock(inputs=inputs, sources=locked))


def load_catalog(
    source: SharedSource, fetcher: Fetcher, core_version: str, settings: Settings
) -> Catalog:
    """Fetch and read the content release a root pins."""
    repository = settings.require("content_repository")
    commit = fetcher.resolve(repository, source.version)
    files = fetcher.files(repository, commit, ("", SKILLS_DIR))
    return parse_catalog(repository, source.version, commit, files, core_version)


def _shared_selection(
    source: SharedSource, catalog: Catalog
) -> tuple[set[str], dict[str, set[str]]]:
    """Return the shared skills and the bundled vendor skills by vendor the source selects."""
    where = f"{catalog.repository} {catalog.tag}"
    entries: set[str] = set()
    for bundle in source.bundles:
        if bundle not in catalog.bundles:
            raise CliError(f"{where} has no bundle `{bundle}`{_closest(bundle, catalog.bundles)}.")
        entries.update(catalog.bundles[bundle].skills)
    if unknown := [entry for entry in source.exclude if entry not in entries]:
        raise CliError(f"`exclude` names skills no selected bundle has: {', '.join(unknown)}.")
    entries -= set(source.exclude)
    for name in source.skills:
        if name not in catalog.shared:
            raise CliError(f"{where} has no shared skill `{name}`{_closest(name, catalog.shared)}.")
    shared = {entry for entry in entries if "/" not in entry} | set(source.skills)
    return shared, vendor_skills(entries)


def _vendor(
    name: str,
    catalog: Catalog,
    direct: VendorSource | None,
    bundled: set[str],
    fetcher: Fetcher,
) -> tuple[LockedSource, dict[str, dict[str, bytes]], dict[str, bytes]]:
    """Resolve one vendor: its lock entry, its skills' files and its license_files files."""
    vendor: Vendor = catalog.vendor(name)
    if direct is not None:
        tag, pinned_by = direct.version, "repo"
    else:
        tag, pinned_by = catalog.bundled_version(name), f"{SHARED}@{catalog.tag}"
    commit = fetcher.resolve(vendor.repository, tag)
    upstream = fetcher.files(vendor.repository, commit, ("", vendor.skills_path))
    available = upstream_skills(upstream, vendor.skills_path)
    selected = set(bundled)
    if direct is not None:
        if direct.skills == ("*",):
            selected |= set(available) - set(direct.exclude)
        else:
            selected |= set(direct.skills)
    if missing := sorted(selected - set(available)):
        described = "; ".join(f"`{s}`{_closest(s, available)}" for s in missing)
        raise CliError(f"{vendor.repository} {tag} has no skill {described}.")
    files = {skill: available[skill] for skill in sorted(selected)}
    hashes = {skill: content_hash(skill_files) for skill, skill_files in files.items()}
    # Bundled skills at the reviewed version must be the reviewed bytes, whoever pins it.
    reviewed_version = bundled and tag == vendor.version
    if reviewed_version:
        _verify_review(name, catalog, commit, {s: hashes[s] for s in sorted(bundled)})
    license_files = {
        path: data
        for path, data in upstream.items()
        if "/" not in path and path.upper().startswith(LICENSE_PREFIXES)
    }
    entry = LockedSource(
        repository=vendor.repository,
        tag=tag,
        commit=commit,
        pinned_by=pinned_by,
        overrides=vendor.version if bundled and not reviewed_version else None,
        skills=hashes,
    )
    return entry, files, license_files


# The spec ties a skill's name to its folder, so a folder with an invalid name is not a skill.
def upstream_skills(files: dict[str, bytes], skills_path: str) -> dict[str, dict[str, bytes]]:
    """Return a vendor release's skills by name, each with its files."""
    prefix = f"{skills_path.strip('/')}/"
    below = {
        path.removeprefix(prefix): data for path, data in files.items() if path.startswith(prefix)
    }
    folders = sorted(
        path.removesuffix(f"/{SKILL_FILE}") for path in below if path.endswith(f"/{SKILL_FILE}")
    )
    outermost: list[str] = []
    for folder in folders:  # Sorted, so a skill comes before anything inside it.
        if not any(folder.startswith(f"{skill}/") for skill in outermost):
            outermost.append(folder)
    skills: dict[str, dict[str, bytes]] = {}
    for folder in outermost:
        name = folder.rpartition("/")[2]
        if not is_valid_name(name):
            continue
        if name in skills:
            raise CliError(f"Two skills below `{skills_path}` are named `{name}`.")
        skills[name] = {
            path.removeprefix(f"{folder}/"): data
            for path, data in below.items()
            if path.startswith(f"{folder}/")
        }
    return skills


def _verify_review(name: str, catalog: Catalog, commit: str, hashes: dict[str, str]) -> None:
    """Require bundled vendor skills to be exactly what the content release reviewed."""
    reviewed = catalog.reviewed[name]
    if commit != reviewed.commit:
        raise CliError(
            f"{reviewed.repository} {reviewed.tag} now points to {commit[:12]}, but "
            f"{catalog.repository} {catalog.tag} reviewed {reviewed.commit[:12]}: the tag moved. "
            "Nothing was changed."
        )
    if changed := [skill for skill, value in hashes.items() if reviewed.skills.get(skill) != value]:
        raise CliError(
            f"{name} skills differ from what {catalog.repository} {catalog.tag} reviewed: "
            f"{', '.join(changed)}. Nothing was changed."
        )


def _closest(name: str, candidates: Iterable[str]) -> str:
    """Return a ``; did you mean …`` suffix, or nothing."""
    close = difflib.get_close_matches(name, list(candidates), n=3)
    return f" (did you mean {', '.join(f'`{c}`' for c in close)}?)" if close else ""

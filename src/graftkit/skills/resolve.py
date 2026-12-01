"""Turning a root's ``[skills.sources]`` into the exact skills it should hold.

Resolution asks the fetcher for the pinned content release and vendor releases and returns
every wanted skill's files, the vendors' licence files, and the lock that records them. It
writes nothing. Bundled vendor skills are checked against the content release's
``vendors.lock``: a moved tag or changed content fails here, before anything is written.
"""

from __future__ import annotations

import difflib
from collections.abc import Iterable

from cli_interview_kit import CliError
from pydantic import BaseModel, ConfigDict, Field

from graftkit.config import SHARED, SharedSource, SkillsConfig, VendorSource
from graftkit.settings import Settings
from graftkit.skills.catalog import ROOT_FILES, SKILLS_DIR, Catalog, Vendor, parse_catalog
from graftkit.skills.content import content_hash
from graftkit.skills.fetch import Fetcher
from graftkit.skills.lock import Lock, LockedSource, fingerprint
from graftkit.skills.spec import SKILL_FILE

LICENSES_DIR = ".agents/licenses"
"""Where each vendor's licence files are kept, one folder per vendor."""
LEGAL_PREFIXES = ("LICENSE", "LICENCE", "NOTICE", "COPYING")


class Wanted(BaseModel):
    """One skill a root should hold, with its files."""

    model_config = ConfigDict(frozen=True)

    name: str = Field(description="The skill's name and folder.")
    source: str = Field(description="The source that provides it.")
    files: dict[str, bytes] = Field(description="Its files by path relative to its folder.")
    hash: str = Field(description="The content hash of its files.")


class Resolution(BaseModel):
    """Everything the sources say a root should hold."""

    model_config = ConfigDict(frozen=True)

    skills: dict[str, Wanted] = Field(description="Wanted skills by name.")
    legal: dict[str, dict[str, bytes]] = Field(description="Licence files by vendor name.")
    lock: Lock = Field(description="The lock recording this resolution.")
    catalog: Catalog | None = Field(description="The content release, if the root uses one.")


def resolve(
    skills: SkillsConfig, fetcher: Fetcher, core_version: str, settings: Settings
) -> Resolution:
    """Resolve a root's skill sources."""
    inputs = fingerprint(skills)
    source = skills.shared
    if source is None:
        return Resolution(skills={}, legal={}, lock=Lock(inputs=inputs, sources={}), catalog=None)
    catalog = load_catalog(source, fetcher, core_version, settings)
    wanted: dict[str, Wanted] = {}
    locked: dict[str, LockedSource] = {}
    shared, bundled = _shared_selection(source, catalog)
    for name in sorted(shared):
        files = catalog.shared[name]
        wanted[name] = Wanted(name=name, source=SHARED, files=files, hash=content_hash(files))
    locked[SHARED] = LockedSource(
        repository=catalog.repository,
        tag=catalog.tag,
        commit=catalog.commit,
        skills={name: wanted[name].hash for name in sorted(shared)},
    )
    legal: dict[str, dict[str, bytes]] = {}
    for vendor_name in sorted(set(bundled) | set(skills.vendors)):
        if vendor_name not in catalog.vendors:
            raise CliError(
                f"Vendor `{vendor_name}` is not on the allow-list of {catalog.repository} "
                f"{catalog.tag}. Allow-listed: {', '.join(sorted(catalog.vendors)) or 'none'}."
            )
        entry, files, licence = _vendor(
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
            wanted[name] = Wanted(
                name=name, source=vendor_name, files=skill_files, hash=entry.skills[name]
            )
        locked[vendor_name] = entry
        legal[vendor_name] = licence
    return Resolution(
        skills=wanted, legal=legal, lock=Lock(inputs=inputs, sources=locked), catalog=catalog
    )


def load_catalog(
    source: SharedSource, fetcher: Fetcher, core_version: str, settings: Settings
) -> Catalog:
    """Fetch and read the content release a root pins."""
    repository = settings.require("content_repository")
    commit = fetcher.resolve(repository, source.version)
    files = fetcher.files(repository, commit, ("", SKILLS_DIR))
    root_files = {path: data for path, data in files.items() if path in ROOT_FILES}
    skill_files = {path: data for path, data in files.items() if path.startswith(f"{SKILLS_DIR}/")}
    return parse_catalog(
        repository, source.version, commit, {**root_files, **skill_files}, core_version
    )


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
    bundled: dict[str, set[str]] = {}
    for entry in entries:
        vendor, _, skill = entry.rpartition("/")
        if vendor:
            bundled.setdefault(vendor, set()).add(skill)
    return shared, bundled


def _vendor(
    name: str,
    catalog: Catalog,
    direct: VendorSource | None,
    bundled: set[str],
    fetcher: Fetcher,
) -> tuple[LockedSource, dict[str, dict[str, bytes]], dict[str, bytes]]:
    """Resolve one vendor: its lock entry, its skills' files and its licence files."""
    vendor: Vendor = catalog.vendors[name]
    if direct is not None:
        tag, pinned_by = direct.version, "repo"
    else:
        # A bundled vendor always has a version: parse_catalog checks it.
        tag, pinned_by = vendor.version or "", f"{SHARED}@{catalog.tag}"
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
    licence = {
        path: data
        for path, data in upstream.items()
        if "/" not in path and path.upper().startswith(LEGAL_PREFIXES)
    }
    entry = LockedSource(
        repository=vendor.repository,
        tag=tag,
        commit=commit,
        pinned_by=pinned_by,
        overrides=vendor.version if bundled and not reviewed_version else None,
        skills=hashes,
    )
    return entry, files, licence


# A skill is any folder below ``skills_path`` that holds a ``SKILL.md``, at any depth, so one path
# covers a vendor that groups its skills (``plugins/<plugin>/skills/<skill>``). A skill's own
# subfolders belong to it, even if they hold a ``SKILL.md`` themselves.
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

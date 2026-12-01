"""The content workflow: maintain the content repository and propose changes to it.

``review`` runs in the content repository: it pins every bundled vendor skill by commit and
content hash in ``vendors.lock``, then checks the whole release. ``promote`` runs in any root:
it proposes one of its own skills, or a vendor skill, to the content repository as a pull
request, reviewed there like any other change.
"""

from __future__ import annotations

import json
import tomllib
from collections.abc import Callable
from pathlib import Path

import tomlkit
from cli_interview_kit import CliError
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from tomlkit.items import Table

from graftkit import __version__
from graftkit.config import SHARED
from graftkit.errors import one_line
from graftkit.identity import CLI_NAME
from graftkit.root import Repo
from graftkit.skills.catalog import (
    BUNDLES_FILE,
    MANIFEST_FILE,
    REVIEWED_FORMAT,
    ROOT_FILES,
    SKILLS_DIR,
    VENDORS_FILE,
    VENDORS_LOCK_FILE,
    BundlesFile,
    ReviewedFile,
    ReviewedVendor,
    VendorsFile,
    parse_catalog,
)
from graftkit.skills.content import content_hash, read_folder, write_folder
from graftkit.skills.edit import child_table, names, set_names
from graftkit.skills.fetch import Fetcher
from graftkit.skills.harness import CANONICAL_DIR
from graftkit.skills.lock import load_lock
from graftkit.skills.publish import Publisher
from graftkit.skills.resolve import upstream_skills
from graftkit.skills.spec import Finding, check_skill


class ReviewReport(BaseModel):
    """What ``review`` pinned and found."""

    model_config = ConfigDict(frozen=True)

    reviewed: dict[str, ReviewedVendor] = Field(description="The pins, by vendor.")
    changed: bool = Field(description="Whether vendors.lock differs from what it was.")
    findings: dict[str, tuple[Finding, ...]] = Field(description="Shared skills' findings.")
    problems: tuple[str, ...] = Field(description="Why the release is not ready; empty if it is.")


def review(folder: Path, github: Fetcher, *, check: bool = False) -> ReviewReport:
    """Pin every bundled vendor skill in ``vendors.lock`` and check the release."""
    if not (folder / MANIFEST_FILE).is_file():
        raise CliError(f"{folder} has no {MANIFEST_FILE}; run this in the content repository.")
    try:
        bundles = BundlesFile.model_validate(_toml(folder / BUNDLES_FILE)).bundles
        vendors = VendorsFile.model_validate(_toml(folder / VENDORS_FILE)).vendors
    except ValidationError as error:
        raise CliError(f"Invalid {BUNDLES_FILE} or {VENDORS_FILE}: {one_line(error)}.") from error
    wanted: dict[str, set[str]] = {}
    for bundle in bundles.values():
        for entry in bundle.skills:
            vendor, _, skill = entry.rpartition("/")
            if vendor:
                wanted.setdefault(vendor, set()).add(skill)
    reviewed: dict[str, ReviewedVendor] = {}
    for name in sorted(wanted):
        vendor = vendors.get(name)
        if vendor is None or vendor.version is None:
            continue  # parse_catalog below reports a bundled vendor without an allow-listed pin.
        commit = github.resolve(vendor.repository, vendor.version)
        available = upstream_skills(
            github.files(vendor.repository, commit, (vendor.skills_path,)), vendor.skills_path
        )
        if missing := sorted(wanted[name] - set(available)):
            raise CliError(
                f"{vendor.repository} {vendor.version} has no skill {', '.join(missing)}."
            )
        reviewed[name] = ReviewedVendor(
            repository=vendor.repository,
            tag=vendor.version,
            commit=commit,
            skills={skill: content_hash(available[skill]) for skill in sorted(wanted[name])},
        )
    text = ReviewedFile(lock_version=REVIEWED_FORMAT, vendors=reviewed).model_dump_json(indent=2)
    lock = folder / VENDORS_LOCK_FILE
    changed = _read_json(lock) != json.loads(text)
    problems: list[str] = []
    if changed and check:
        problems.append(f"{VENDORS_LOCK_FILE} is out of date; run `skills review`")
    elif changed:
        _ = lock.write_text(text + "\n", encoding="utf-8")
    try:
        _ = parse_catalog("(working tree)", "-", "-", _release_files(folder), __version__)
    except CliError as error:
        problems.append(str(error))
    shared = folder / SKILLS_DIR
    findings = {
        skill.name: tuple(check_skill(skill))
        for skill in sorted(shared.iterdir() if shared.is_dir() else [])
        if skill.is_dir()
    }
    if errors := sum(f.level == "error" for found in findings.values() for f in found):
        problems.append(f"{errors} shared skill error(s)")
    return ReviewReport(
        reviewed=reviewed, changed=changed, findings=findings, problems=tuple(problems)
    )


# ``skill`` is one of this root's own skills, copied into the content repository's ``skills/``, or
# ``vendor/skill``, added to a bundle with ``vendors.lock`` regenerated. A vendor must already be on
# the allow-list: allow-listing is its own reviewed change.
def promote(
    repo: Repo, github: Fetcher, publisher: Publisher, skill: str, bundle: str | None
) -> str:
    """Propose a skill to the content repository as a pull request."""
    repository = repo.settings.require("content_repository")
    vendor, _, name = skill.rpartition("/")
    if vendor:
        if bundle is None:
            raise CliError("A vendor skill is shared through a bundle; name one with --bundle.")
        change = _promote_vendor(vendor, name, bundle, github)
        title = f"Add {skill} to the {bundle} bundle"
    else:
        files = _local_files(repo, name)
        change = _promote_local(name, files, bundle, github)
        title = f"Add the shared skill {name}"
    ways = [f"through the `{bundle}` bundle"] if bundle else []
    if not vendor:
        ways.append(f"with `{CLI_NAME} skills add {SHARED} {name}`")
    body = (
        f"Proposed with `{CLI_NAME} skills promote` from `{repo.root.name}`.\n\n"
        f"After this is merged and released, repositories get it {' or '.join(ways)}."
    )
    return publisher.propose(repository, f"promote/{name}", title, body, change)


def _local_files(repo: Repo, name: str) -> dict[str, bytes]:
    """Return one of the root's own skills, refusing managed ones."""
    lock = load_lock(repo.root)
    if lock is not None and name in lock.managed():
        raise CliError(f"`{name}` comes from `{lock.managed()[name]}`, not from this repository.")
    files = read_folder(repo.root / CANONICAL_DIR / name)
    if not files:
        raise CliError(f"This root has no skill `{name}` in {CANONICAL_DIR}.")
    return files


def _promote_local(
    name: str, files: dict[str, bytes], bundle: str | None, github: Fetcher
) -> Callable[[Path], None]:
    """Return the change that adds a local skill to the content repository."""

    def change(clone: Path) -> None:
        target = clone / SKILLS_DIR / name
        if target.exists():
            raise CliError(f"The content repository already has a shared skill `{name}`.")
        write_folder(target, files)
        if bundle:
            _add_to_bundle(clone, bundle, name)
        _require_ready(review(clone, github))

    return change


def _promote_vendor(vendor: str, name: str, bundle: str, github: Fetcher) -> Callable[[Path], None]:
    """Return the change that adds an allow-listed vendor's skill to a bundle."""

    def change(clone: Path) -> None:
        path = clone / VENDORS_FILE
        document = tomlkit.parse(path.read_text(encoding="utf-8"))
        vendors = child_table(document, "vendors")
        if vendor not in vendors:
            raise CliError(
                f"`{vendor}` is not on the allow-list. Allow-listing a vendor is a security "
                f"review: propose it in {VENDORS_FILE} first."
            )
        table: Table = child_table(vendors, vendor)
        if "version" not in table:
            table["version"] = github.latest_release(str(table["repository"]))
            _ = path.write_text(tomlkit.dumps(document), encoding="utf-8")
        _add_to_bundle(clone, bundle, f"{vendor}/{name}")
        _require_ready(review(clone, github))

    return change


def _add_to_bundle(clone: Path, bundle: str, entry: str) -> None:
    """Add a skill to a bundle in bundles.toml, creating the bundle if needed."""
    path = clone / BUNDLES_FILE
    document = tomlkit.parse(path.read_text(encoding="utf-8") if path.is_file() else "")
    table = child_table(child_table(document, "bundles", super_table=True), bundle)
    if entry in names(table, "skills"):
        raise CliError(f"The `{bundle}` bundle already has `{entry}`.")
    set_names(table, "skills", [*names(table, "skills"), entry])
    _ = path.write_text(tomlkit.dumps(document), encoding="utf-8")


def _require_ready(report: ReviewReport) -> None:
    """Refuse to propose a release that would not pass review."""
    if report.problems:
        raise CliError("The proposed release would not pass review: " + "; ".join(report.problems))


def _release_files(folder: Path) -> dict[str, bytes]:
    """Return the working tree's files as a release has them: root files and skills/."""
    files = {name: (folder / name).read_bytes() for name in ROOT_FILES if (folder / name).is_file()}
    for path, data in read_folder(folder / SKILLS_DIR).items():
        files[f"{SKILLS_DIR}/{path}"] = data
    return files


def _read_json(path: Path) -> object:
    """Read a JSON file; a missing or unreadable one (say, after a merge conflict) is None."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _toml(path: Path) -> dict[str, object]:
    """Read a TOML file; missing means empty."""
    if not path.is_file():
        return {}
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as error:
        raise CliError(f"{path.name} is not valid TOML: {error}.") from error

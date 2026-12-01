"""The skills workflow: everything ``graftkit skills`` does, returned as reports.

``SkillsWorkflow`` reads a root's ``[skills]`` table and lock and carries out one operation per
method. It never prints: each method returns a report the command renders. User errors are
``CliError``; problems a report describes (drift, strays, invalid local skills) are listed in
its ``problems`` for the command to turn into the exit status after rendering everything.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Literal

from cli_interview_kit import CliError
from pydantic import BaseModel, ConfigDict, Field
from tomlkit.items import Table as TomlTable

from graftkit import __version__
from graftkit.config import SHARED, SkillsConfig
from graftkit.identity import CLI_NAME, CONFIG_FILE, LOCK_FILE
from graftkit.root import Repo
from graftkit.skills.content import content_hash, read_folder, write_folder
from graftkit.skills.edit import child_table, edit_sources, names, set_names
from graftkit.skills.fetch import Fetcher
from graftkit.skills.generate import GENERATED_SKILL
from graftkit.skills.harness import CANONICAL_DIR, HarnessName
from graftkit.skills.install import (
    Drift,
    SkillChange,
    apply_install,
    drift,
    plan_install,
)
from graftkit.skills.links import LinkPlan, apply_links, plan_links, skill_names
from graftkit.skills.lock import Lock, fingerprint, load_lock, save_lock
from graftkit.skills.publish import Publisher
from graftkit.skills.resolve import Resolution, load_catalog, resolve
from graftkit.skills.spec import SKILL_FILE, Finding, check_skill

SKILL_TEMPLATE = """\
---
name: {name}
description: {description}
---

# {title}

<!-- What the agent should do, step by step. Keep this file short: move detail into
references/ and link to it, e.g. [the details](references/details.md). -->
"""


class _Report(BaseModel):
    """Base for the workflow's reports: immutable."""

    model_config = ConfigDict(frozen=True)


class SkillRow(_Report):
    """One skill as ``status`` shows it."""

    name: str = Field(description="The skill.")
    origin: str = Field(description="The source that owns it, or ``local``.")
    version: str | None = Field(description="The source's tag; None for a local skill.")
    state: Literal["ok", "missing", "modified"] = Field(description="Against the lock.")
    links_pending: bool = Field(description="Whether a harness's link is out of step.")
    findings: tuple[Finding, ...] = Field(description="Validation findings; local skills only.")


class Status(_Report):
    """The root's skills, offline."""

    harnesses: tuple[HarnessName, ...] = Field(description="The harnesses the root serves.")
    rows: tuple[SkillRow, ...] = Field(description="Every skill, sorted by name.")
    links: LinkPlan = Field(description="Link changes a sync would make, and strays.")
    stale: bool = Field(description="Whether the lock is out of date with graftkit.toml.")
    overrides: tuple[tuple[str, str, str], ...] = Field(
        description="``(vendor, pinned tag, reviewed tag)`` for each overridden review."
    )


class SyncReport(_Report):
    """What a sync did, or (with ``check``) would do."""

    check: bool = Field(description="Whether nothing was written.")
    changes: tuple[SkillChange, ...] = Field(description="Managed skill changes made.")
    drift: tuple[Drift, ...] = Field(description="Managed skills that differ from the lock.")
    links: LinkPlan = Field(description="Link changes made (or pending), and strays.")
    findings: dict[str, tuple[Finding, ...]] = Field(description="Local skills' findings.")
    total: int = Field(description="Skills in the root.")
    local: int = Field(description="Of which local.")
    problems: tuple[str, ...] = Field(description="Why the root is not in step; empty if it is.")


class UpdateReport(_Report):
    """The pins an update moved, and the sync that followed."""

    moves: tuple[tuple[str, str, str], ...] = Field(description="``(source, from, to)``.")
    sync: SyncReport | None = Field(description="The sync, or None when nothing moved.")
    pull_request: str | None = Field(
        default=None, description="The pull request's URL, when the update was proposed as one."
    )


class VendorRow(_Report):
    """One allow-listed vendor."""

    name: str = Field(description="The vendor.")
    repository: str = Field(description="``owner/name``.")
    reviewed: str | None = Field(description="The version the content release reviewed.")
    use: str = Field(description="How this root uses it: ``pins <tag>``, ``bundled`` or ``—``.")
    description: str = Field(description="What it provides.")


class Vendors(_Report):
    """The allow-list at the pinned content release."""

    repository: str = Field(description="The content repository.")
    tag: str = Field(description="The content release.")
    rows: tuple[VendorRow, ...] = Field(description="The vendors, sorted by name.")


class SkillsWorkflow:
    """The skills operations on one root."""

    def __init__(
        self, repo: Repo, github: Fetcher, generated: Callable[[], dict[str, bytes]]
    ) -> None:
        self.repo = repo
        self.skills = _skills_table(repo)
        self.github = github
        self.generated = generated

    def status(self) -> Status:
        """Report every skill, its origin and state, offline."""
        root = self.repo.root
        lock = load_lock(root)
        owned = lock.managed() if lock else {}
        states: dict[str, Literal["missing", "modified"]] = {
            d.name: d.state for d in drift(root, lock)
        }
        links = plan_links(root, self.skills.harnesses, skill_names(root))
        pending = {change.path.rsplit("/", 1)[1] for change in links.changes}
        rows: list[SkillRow] = []
        for name in sorted(set(skill_names(root)) | set(owned)):
            source = lock.sources.get(owned[name]) if lock and name in owned else None
            rows.append(
                SkillRow(
                    name=name,
                    origin=owned.get(name, "local"),
                    version=source.tag if source else None,
                    state=states.get(name, "ok"),
                    links_pending=name in pending,
                    findings=_findings(root, name, owned),
                )
            )
        overrides = tuple(
            (name, source.tag, source.overrides)
            for name, source in (lock.sources.items() if lock else ())
            if source.overrides
        )
        return Status(
            harnesses=self.skills.harnesses,
            rows=tuple(rows),
            links=links,
            stale=_stale(self.skills, lock),
            overrides=overrides,
        )

    # ``check`` stays offline and writes nothing. Otherwise GitHub is asked only when the lock is
    # stale, managed skills drifted, or ``force`` reinstalls them.
    def sync(self, *, check: bool = False, force: bool = False) -> SyncReport:
        """Bring the root in step with its sources, links and specification, or check it is."""
        root = self.repo.root
        lock = load_lock(root)
        stale = _stale(self.skills, lock)
        drifted = drift(root, lock)
        problems: list[str] = []
        changes: list[SkillChange] = []
        if check:
            if stale:
                problems.append(f"{LOCK_FILE} is out of date with {CONFIG_FILE}")
            if drifted:
                problems.append(f"{len(drifted)} managed skill(s) differ from {LOCK_FILE}")
        elif stale or drifted or force:
            resolution = self._resolve()
            changes = plan_install(root, lock, resolution, force=force)
            lock = self._install(lock, resolution, changes)
            drifted = []
        lock, outdated = self._generate(lock, check=check)
        if outdated:
            problems.append(outdated)
        links = plan_links(root, self.skills.harnesses, skill_names(root))
        if not check:
            apply_links(root, links)
        local = _local(self.repo, lock)
        findings = {name: tuple(check_skill(root / CANONICAL_DIR / name)) for name in local}
        errors = sum(f.level == "error" for found in findings.values() for f in found)
        if check and links.changes:
            problems.append(f"{len(links.changes)} link change(s) pending")
        if links.strays:
            problems.append(f"{len(links.strays)} stray entry or entries in link folders")
        if errors:
            problems.append(f"{errors} skill error(s)")
        return SyncReport(
            check=check,
            changes=tuple(changes),
            drift=tuple(drifted),
            links=links,
            findings=findings,
            total=len(skill_names(root)),
            local=len(local),
            problems=tuple(problems),
        )

    def update(
        self, source: str | None = None, to: str | None = None, publisher: Publisher | None = None
    ) -> UpdateReport:
        """Move source pins to their latest release (or ``to``), then sync."""
        if to and not source:
            raise CliError("--to needs a source.")
        pinned = ([SHARED] if self.skills.shared else []) + sorted(self.skills.vendors)
        targets = [source] if source else pinned
        if not targets:
            raise CliError("This root pins no sources.")
        repositories = self._repositories(targets)
        moves: list[tuple[str, str, str]] = []
        for name in targets:
            tag = to or self.github.latest_release(repositories[name])
            current = self.skills.sources[name].version
            if tag != current:
                moves.append((name, current, tag))
        if not moves:
            return UpdateReport(moves=(), sync=None)

        def change(sources: TomlTable) -> None:
            for name, _, tag in moves:
                child_table(sources, name)["version"] = tag

        if publisher is None:
            return UpdateReport(moves=tuple(moves), sync=self._edit_and_sync(change))
        reports: list[SyncReport] = []

        def apply() -> None:
            reports.append(self._edit_and_sync(change))

        described = ", ".join(f"{name} {old} -> {new}" for name, old, new in moves)
        url = publisher.propose_here(
            self.repo.root,
            f"{CLI_NAME}/skills-update-{'-'.join(new for _, _, new in moves)}",
            f"Update skills: {described}",
            f"Opened by `{CLI_NAME} skills update --pr`.\n\n{described}",
            apply,
        )
        return UpdateReport(moves=tuple(moves), sync=reports[0], pull_request=url)

    def add(
        self,
        source: str,
        skills: list[str] | None = None,
        bundles: list[str] | None = None,
        *,
        every: bool = False,
    ) -> SyncReport:
        """Add a source's skills or bundles to the root, then sync."""
        added, bundles = list(skills or []), list(bundles or [])
        if source == SHARED:
            return self._edit_and_sync(self._add_shared(added, bundles, every=every))
        return self._edit_and_sync(self._add_vendor(source, added, bundles, every=every))

    # A skill a remaining bundle provides is excluded from it; a skill only a removed bundle
    # provided goes with the bundle.
    def remove(
        self, source: str, skills: list[str] | None = None, bundles: list[str] | None = None
    ) -> SyncReport:
        """Remove skills, bundles or a whole source from the root, then sync."""
        removed, bundles = list(skills or []), list(bundles or [])
        shared_source = self.skills.shared
        if source != SHARED and bundles:
            raise CliError(f"--bundle is for `{SHARED}`.")
        if source not in self.skills.sources and not (removed and shared_source):
            raise CliError(f"This root has no source `{source}`.")
        whole = not removed and not bundles
        if whole and source == SHARED and self.skills.vendors:
            raise CliError("Remove the vendor sources first: the allow-list approves them.")
        used = shared_source.bundles if shared_source else ()
        if unknown := [b for b in bundles if b not in used]:
            raise CliError(f"This root does not use bundles: {', '.join(unknown)}.")
        provided: set[str] = set()
        dropped: set[str] = set()
        if shared_source is not None and not whole:
            catalog = load_catalog(shared_source, self.github, __version__, self.repo.settings)
            for bundle in used:
                entries = catalog.bundles[bundle].skills if bundle in catalog.bundles else ()
                (dropped if bundle in bundles else provided).update(entries)
        if whole:

            def drop(sources: TomlTable) -> None:
                del sources[source]

            return self._edit_and_sync(drop)
        return self._edit_and_sync(_removal(source, removed, bundles, provided, dropped))

    def vendors(self) -> Vendors:
        """Report the allow-list at the pinned content release."""
        shared_source = self.skills.shared
        if shared_source is None:
            raise CliError(f"This root has no `{SHARED}` source, so no allow-list.")
        catalog = load_catalog(shared_source, self.github, __version__, self.repo.settings)
        bundled = {
            entry.split("/")[0]
            for bundle in shared_source.bundles
            if bundle in catalog.bundles
            for entry in catalog.bundles[bundle].skills
            if "/" in entry
        }
        rows = tuple(
            VendorRow(
                name=name,
                repository=vendor.repository,
                reviewed=vendor.version,
                use=(
                    f"pins {self.skills.vendors[name].version}"
                    if name in self.skills.vendors
                    else ("bundled" if name in bundled else "—")
                ),
                description=vendor.description,
            )
            for name, vendor in sorted(catalog.vendors.items())
        )
        return Vendors(repository=catalog.repository, tag=catalog.tag, rows=rows)

    def validate(self) -> dict[str, tuple[Finding, ...]]:
        """Check the root's own skills against the specification."""
        local = _local(self.repo, load_lock(self.repo.root))
        return {name: tuple(check_skill(self.repo.root / CANONICAL_DIR / name)) for name in local}

    def new(self, name: str, description: str) -> LinkPlan:
        """Create a local skill, then link every skill (the generated one too) for every harness."""
        folder = self.repo.root / CANONICAL_DIR / name
        if folder.exists():
            raise CliError(f"{CANONICAL_DIR}/{name} already exists.")
        folder.mkdir(parents=True)
        text = SKILL_TEMPLATE.format(
            name=name,
            description=_yaml_string(" ".join(description.split())),
            title=name.replace("-", " ").capitalize(),
        )
        _ = (folder / SKILL_FILE).write_text(text, encoding="utf-8")
        _ = self._generate(load_lock(self.repo.root), check=False)
        links = plan_links(self.repo.root, self.skills.harnesses, skill_names(self.repo.root))
        apply_links(self.repo.root, links)
        return links

    def _resolve(self) -> Resolution:
        """Resolve the root's sources against the pinned releases."""
        return resolve(self.skills, self.github, __version__, self.repo.settings)

    def _install(
        self, lock: Lock | None, resolution: Resolution, changes: list[SkillChange]
    ) -> Lock | None:
        """Write planned skill changes and the new lock; return the lock now in force."""
        apply_install(self.repo.root, lock, resolution, changes)
        new = resolution.lock.model_copy(update={"generated": lock.generated if lock else {}})
        save_lock(self.repo.root, new)
        return new if new.sources or new.generated else None

    # The generated skill depends only on the root's commands, so it is rebuilt offline whenever
    # they change, without resolving any source. A hand edit is simply overwritten.
    def _generate(self, lock: Lock | None, *, check: bool) -> tuple[Lock | None, str | None]:
        """Write the generated skill and record it, or in check mode report it out of date."""
        files = self.generated()
        digest = content_hash(files)
        folder = self.repo.root / CANONICAL_DIR / GENERATED_SKILL
        on_disk = read_folder(folder)
        recorded = lock.generated.get(GENERATED_SKILL) if lock else None
        if on_disk and recorded is None and content_hash(on_disk) != digest:
            raise CliError(
                f"A local skill is named `{GENERATED_SKILL}`, the skill {CLI_NAME} generates; "
                "rename it."
            )
        if recorded == digest and on_disk and content_hash(on_disk) == digest:
            return lock, None
        if check:
            return lock, f"the generated `{GENERATED_SKILL}` skill is out of date"
        write_folder(folder, files)
        base = lock or Lock(inputs=fingerprint(self.skills), sources={})
        new = base.model_copy(update={"generated": {GENERATED_SKILL: digest}})
        save_lock(self.repo.root, new)
        return new, None

    # Resolution and planning run before anything but graftkit.toml is written, so an unknown
    # bundle, a missing skill or a clash restores the file and changes nothing.
    def _edit_and_sync(self, change: Callable[[TomlTable], None]) -> SyncReport:
        """Edit the sources, install, and sync; a bad edit leaves graftkit.toml unchanged."""
        path = self.repo.root / CONFIG_FILE
        original = path.read_text(encoding="utf-8")
        edit_sources(self.repo.root, change)
        edited = SkillsWorkflow(Repo.load(self.repo.root), self.github, self.generated)
        lock = load_lock(edited.repo.root)
        try:
            resolution = edited._resolve()
            changes = plan_install(edited.repo.root, lock, resolution)
        except CliError as error:
            _ = path.write_text(original, encoding="utf-8")
            raise CliError(f"{error} {CONFIG_FILE} is unchanged.") from error
        _ = edited._install(lock, resolution, changes)
        report = edited.sync()
        return report.model_copy(update={"changes": tuple(changes)})

    def _repositories(self, targets: list[str]) -> dict[str, str]:
        """Return each target source's repository, refusing ones this root does not pin."""
        shared_source = self.skills.shared
        repositories: dict[str, str] = {}
        vendors = [name for name in targets if name != SHARED]
        if SHARED in targets:
            if shared_source is None:
                raise CliError("This root has no shared source.")
            repositories[SHARED] = self.repo.settings.require("content_repository")
        if vendors and shared_source is None:
            raise CliError(f"This root pins no vendor `{vendors[0]}`.")
        if vendors and shared_source is not None:
            catalog = load_catalog(shared_source, self.github, __version__, self.repo.settings)
            for name in vendors:
                if name not in self.skills.vendors:
                    raise CliError(
                        f"`{name}` is not pinned by this root. A bundled vendor moves with the "
                        f"content release: update `{SHARED}`, or add "
                        f"`[skills.sources.{name}]` to override its version."
                    )
                repositories[name] = catalog.vendors[name].repository
        return repositories

    def _add_shared(
        self, added: list[str], bundles: list[str], *, every: bool
    ) -> Callable[[TomlTable], None]:
        """Return the edit that adds shared skills and bundles."""
        if every:
            raise CliError("--all is for vendors; name bundles or skills instead.")
        if not added and not bundles:
            raise CliError("Name skills or --bundle to add.")
        shared_source = self.skills.shared
        version = shared_source.version if shared_source else None
        version = version or self.github.latest_release(
            self.repo.settings.require("content_repository")
        )

        def change(sources: TomlTable) -> None:
            table = child_table(sources, SHARED)
            table["version"] = version
            set_names(table, "bundles", names(table, "bundles") + bundles)
            set_names(table, "skills", names(table, "skills") + added)
            set_names(table, "exclude", [n for n in names(table, "exclude") if n not in added])

        return change

    def _add_vendor(
        self, source: str, added: list[str], bundles: list[str], *, every: bool
    ) -> Callable[[TomlTable], None]:
        """Return the edit that adds a vendor's skills."""
        if bundles:
            raise CliError(f"--bundle is for `{SHARED}`.")
        if not added and not every:
            raise CliError("Name skills, or --all.")
        shared_source = self.skills.shared
        if shared_source is None:
            raise CliError(
                "Vendors must be on the content release's allow-list: add "
                f"`{SHARED}` first (`{CLI_NAME} skills add {SHARED} --bundle …`)."
            )
        catalog = load_catalog(shared_source, self.github, __version__, self.repo.settings)
        if source not in catalog.vendors:
            raise CliError(
                f"`{source}` is not on the allow-list of {catalog.repository} {catalog.tag}. "
                f"Allow-listed: {', '.join(sorted(catalog.vendors)) or 'none'}."
            )
        # Keep an existing pin; otherwise start from the reviewed version, so adding a skill
        # never moves a bundled vendor off what the content release reviewed.
        existing = self.skills.vendors.get(source)
        vendor = catalog.vendors[source]
        version = existing.version if existing else vendor.version
        version = version or self.github.latest_release(vendor.repository)

        def change(sources: TomlTable) -> None:
            table = child_table(sources, source)
            table["version"] = version
            current = names(table, "skills")
            if every:
                set_names(table, "skills", ["*"])
                set_names(table, "exclude", [])
            elif current == ["*"]:
                set_names(table, "exclude", [n for n in names(table, "exclude") if n not in added])
            else:
                set_names(table, "skills", current + added)
            qualified = {f"{source}/{name}" for name in added}
            shared = child_table(sources, SHARED)
            set_names(
                shared, "exclude", [n for n in names(shared, "exclude") if n not in qualified]
            )

        return change


def _removal(
    source: str, removed: list[str], bundles: list[str], provided: set[str], dropped: set[str]
) -> Callable[[TomlTable], None]:
    """Return the edit that removes skills and bundles, excluding bundled skills exactly."""

    def change(sources: TomlTable) -> None:
        excluded: list[str] = []
        unknown: list[str] = []
        if source == SHARED:
            table = child_table(sources, SHARED)
            set_names(table, "bundles", [b for b in names(table, "bundles") if b not in bundles])
            listed = names(table, "skills")
            set_names(table, "skills", [n for n in listed if n not in removed])
            for name in removed:
                if name in provided:
                    excluded.append(name)
                elif name not in listed and name not in dropped:
                    unknown.append(name)
        else:
            listed = names(child_table(sources, source), "skills") if source in sources else []
            if listed == ["*"]:
                table = child_table(sources, source)
                set_names(table, "exclude", names(table, "exclude") + removed)
            else:
                if listed:
                    table = child_table(sources, source)
                    set_names(table, "skills", [n for n in listed if n not in removed])
                for name in removed:
                    qualified = f"{source}/{name}"
                    if qualified in provided:
                        excluded.append(qualified)
                    elif name not in listed and qualified not in dropped:
                        unknown.append(name)
        if unknown:
            raise CliError(f"This root does not install from `{source}`: {', '.join(unknown)}.")
        shared = child_table(sources, SHARED)
        set_names(
            shared, "exclude", [n for n in names(shared, "exclude") + excluded if n in provided]
        )

    return change


def _skills_table(repo: Repo) -> SkillsConfig:
    """Return the root's skills table, or explain how to add one."""
    if repo.config.skills is None:
        raise CliError(
            f"{CONFIG_FILE} has no [skills] table; add one, for example "
            '`[skills]` with `harnesses = ["claude", "codex"]`.'
        )
    return repo.config.skills


def _stale(skills: SkillsConfig, lock: Lock | None) -> bool:
    """Whether the lock no longer matches the sources table."""
    if lock is None:
        return bool(skills.sources)
    return lock.inputs != fingerprint(skills)


def _findings(root: Path, name: str, managed: dict[str, str]) -> tuple[Finding, ...]:
    """Validate a root's own skill; managed skills are not this root's to fix."""
    return () if name in managed else tuple(check_skill(root / CANONICAL_DIR / name))


def _local(repo: Repo, lock: Lock | None) -> list[str]:
    """Return the root's own skills: every skill folder no lock entry owns."""
    managed = lock.managed() if lock else {}
    return [name for name in skill_names(repo.root) if name not in managed]


def _yaml_string(value: str) -> str:
    """Return a single-line YAML string, quoted when plain style would change its meaning."""
    plain_safe = not (value[:1] in "!&*?|>'\"%@`#,[]{}-:" or ": " in value or " #" in value)
    if plain_safe:
        return value
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'

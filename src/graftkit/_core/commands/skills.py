"""``skills``: the root's agent skills, for every harness it serves.

Declarations and rendering only; ``workflows.skills.SkillsWorkflow`` does the work.
"""

from __future__ import annotations

from cli_interview_kit import (
    CliError,
    Command,
    Console,
    Example,
    Interview,
    Invocation,
    Option,
    Question,
    non_empty,
)
from rich.table import Table

from graftkit._core.agent import RUN
from graftkit._core.config import SHARED
from graftkit._core.context import Context
from graftkit._core.identity import CLI_NAME, CONFIG_FILE, LOCK_FILE
from graftkit._core.skills.catalog import VENDORS_LOCK_FILE
from graftkit._core.skills.generate import generated_skill
from graftkit._core.skills.harness import CANONICAL_DIR, HARNESSES
from graftkit._core.skills.links import LinkPlan
from graftkit._core.skills.spec import SKILL_FILE, Finding, is_valid_name
from graftkit._core.workflows.content import promote, review
from graftkit._core.workflows.describe import Catalog, describe
from graftkit._core.workflows.skills import SkillsWorkflow, SyncReport

_SOURCE = Option(dest="source", kind="positional", help=f"`{SHARED}`, or a vendor name.")
_SKILLS = Option(dest="skills", kind="positional", nargs="*", help="Skill names.")
_BUNDLE = Option(dest="bundle", kind="append", metavar="NAME", help="A shared bundle.")


def command(context: Context, catalog: Catalog) -> Command:
    """Return the ``skills`` command group; ``catalog`` feeds the generated skill."""
    return Command(
        name="skills",
        help="Manage this root's agent skills for every harness it serves.",
        subcommands=(
            Command(
                name="status",
                annotations=RUN,
                help="Show every skill, where it comes from, and what needs attention.",
                examples=(Example(argv=(), says="List every skill, its origin and its state."),),
                run=lambda i: _status(context, catalog, i),
            ),
            Command(
                name="sync",
                annotations=RUN,
                help="Install the sources' skills, link every skill for each harness, validate.",
                examples=(
                    Example(argv=(), says="Install, link and validate every skill."),
                    Example(
                        argv=("--check",),
                        says="For CI: change nothing, stay offline, fail on any difference.",
                    ),
                ),
                options=(
                    Option(
                        dest="check",
                        kind="switch",
                        exclusive="mode",
                        help="Change nothing and stay offline; fail on any difference or error.",
                    ),
                    Option(
                        dest="force",
                        kind="switch",
                        exclusive="mode",
                        help="Reinstall managed skills, replacing edits made by hand.",
                    ),
                ),
                run=lambda i: _sync(context, catalog, i),
            ),
            Command(
                name="update",
                help="Move source versions to their latest release (or --to), then sync.",
                examples=(
                    Example(
                        argv=("--pr",),
                        says="Move every source to its latest release, as a pull request.",
                    ),
                    Example(argv=(SHARED, "--to", "v1.4.0"), says=f"Move `{SHARED}` to v1.4.0."),
                ),
                options=(
                    Option(
                        dest="source",
                        kind="positional",
                        nargs="?",
                        help=f"`{SHARED}` or a vendor; default every source this root pins.",
                    ),
                    Option(dest="to", metavar="TAG", help="The tag to move to; needs a source."),
                    Option(
                        dest="pr",
                        kind="switch",
                        help="Make the update on a new branch and open a pull request with it.",
                    ),
                ),
                run=lambda i: _update(context, catalog, i),
            ),
            Command(
                name="add",
                annotations=RUN,
                help="Add a source's skills or bundles to this root, then sync.",
                examples=(
                    Example(
                        argv=(SHARED, "--bundle", "common"), says="Add the shared bundle common."
                    ),
                    Example(
                        argv=("databricks", "--all"),
                        says="Add every skill of the vendor databricks.",
                    ),
                ),
                options=(
                    _SOURCE,
                    _SKILLS,
                    _BUNDLE,
                    Option(dest="all", kind="switch", help="Every skill of a vendor."),
                ),
                run=lambda i: _add(context, catalog, i),
            ),
            Command(
                name="remove",
                annotations=RUN,
                help="Remove skills, bundles or a whole source from this root, then sync.",
                examples=(
                    Example(
                        argv=(SHARED, "--bundle", "common"), says="Remove the shared bundle common."
                    ),
                    Example(
                        argv=("databricks",),
                        says="Remove the vendor databricks and all its skills.",
                    ),
                ),
                options=(_SOURCE, _SKILLS, _BUNDLE),
                run=lambda i: _remove(context, catalog, i),
            ),
            Command(
                name="promote",
                help="Propose a skill to the content repository as a pull request.",
                examples=(
                    Example(
                        argv=("release-notes",), says="Propose this root's skill release-notes."
                    ),
                    Example(
                        argv=("databricks/databricks-core", "--bundle", "data"),
                        says="Add a vendor skill to the shared bundle data.",
                    ),
                ),
                options=(
                    Option(
                        dest="skill",
                        kind="positional",
                        help="One of this root's own skills, or `vendor/skill`.",
                    ),
                    Option(dest="bundle", metavar="NAME", help="Add it to this bundle."),
                ),
                run=lambda i: _promote(context, i),
            ),
            Command(
                name="review",
                annotations=RUN,
                help="In the content repository: pin bundled vendor skills, check the release.",
                examples=(
                    Example(
                        argv=(), says=f"Pin every bundled vendor skill in {VENDORS_LOCK_FILE}."
                    ),
                    Example(
                        argv=("--check",),
                        says=f"For CI: fail if {VENDORS_LOCK_FILE} is out of date.",
                    ),
                ),
                options=(
                    Option(
                        dest="check",
                        kind="switch",
                        help=f"Write nothing; fail if {VENDORS_LOCK_FILE} is out of date.",
                    ),
                ),
                run=lambda i: _review(context, i),
            ),
            Command(
                name="vendors",
                annotations=RUN,
                help="List the allow-listed vendors at the pinned content release.",
                examples=(
                    Example(argv=(), says="List the vendors this root may add skills from."),
                ),
                run=lambda i: _vendors(context, catalog, i),
            ),
            Command(
                name="validate",
                annotations=RUN,
                help="Check this root's own skills against the Agent Skills specification.",
                examples=(Example(argv=(), says="Check every skill this root owns."),),
                run=lambda i: _validate(context, catalog, i),
            ),
            Command(
                name="new",
                annotations=RUN,
                help=f"Create a skill in {CANONICAL_DIR} and link it.",
                examples=(
                    Example(
                        argv=(
                            "--yes",
                            "--name",
                            "release-notes",
                            "--description",
                            "Write release notes.",
                        ),
                        says="Create the skill release-notes and link it for every harness.",
                    ),
                ),
                interview=Interview(
                    questions=(
                        Question(
                            key="name",
                            section="skill",
                            kind="text",
                            prompt="Skill name",
                            help="Lowercase letters, digits and hyphens; also the folder name.",
                            required=True,
                            validator=_valid_name,
                        ),
                        Question(
                            key="description",
                            section="skill",
                            kind="text",
                            prompt="Description",
                            help="What the skill does and when to use it; agents choose by it.",
                            required=True,
                            validator=non_empty,
                        ),
                    )
                ),
                run=lambda i: _new(context, catalog, i),
            ),
        ),
    )


def _workflow(context: Context, catalog: Catalog) -> SkillsWorkflow:
    """Return the workflow for the root, or explain why there is none."""
    return SkillsWorkflow(
        context.require_repo(),
        context.github,
        lambda: generated_skill(
            describe(context, catalog()),
            context.require_repo().config.settings.content_repository,
        ),
    )


def _status(context: Context, catalog: Catalog, invocation: Invocation) -> None:
    """Show every skill, its origin and state."""
    status = _workflow(context, catalog).status()
    console = invocation.console
    served = ", ".join(HARNESSES[name].title for name in status.harnesses) or "none"
    console.print(f"Harnesses: {served}")
    if not status.rows:
        console.info(f"No skills in {CANONICAL_DIR}; create one with `{CLI_NAME} skills new`.")
    else:
        table = Table("Skill", "Origin", "Version", "State", "Links", "Check")
        for row in status.rows:
            state = "ok" if row.state == "ok" else f"[red]{row.state}[/]"
            links = "[yellow]out of step[/]" if row.links_pending else "ok"
            check = _summary(row.findings) if row.origin == "local" else "—"
            table.add_row(row.name, row.origin, row.version or "—", state, links, check)
        console.print(table)
    for vendor, tag, reviewed in status.overrides:
        console.warning(
            f"{vendor}: this root pins {tag} over the reviewed {reviewed}, so its bundled "
            "skills are not the reviewed ones."
        )
    if status.stale:
        console.warning(f"{LOCK_FILE} is out of date with {CONFIG_FILE}; run sync.")
    _render_links(console, status.links, applied=False)


def _sync(context: Context, catalog: Catalog, invocation: Invocation) -> None:
    """Sync the root, or check it is in step."""
    report = _workflow(context, catalog).sync(
        check=bool(invocation.options["check"]), force=bool(invocation.options["force"])
    )
    _render_sync(invocation.console, report)


def _update(context: Context, catalog: Catalog, invocation: Invocation) -> None:
    """Move source pins forward and sync, or open the update as a pull request."""
    options = invocation.options
    git = context.git if options["pr"] else None
    report = _workflow(context, catalog).update(options["source"], options["to"], git)
    for source, current, tag in report.moves:
        invocation.console.info(f"{source}: {current} -> {tag}")
    if report.sync is None:
        invocation.console.success("Every source is already at its latest release.")
        return
    _render_sync(invocation.console, report.sync)
    if report.pull_request:
        invocation.console.success(f"Opened {report.pull_request}")


def _promote(context: Context, invocation: Invocation) -> None:
    """Propose a skill to the content repository."""
    url = promote(
        context.require_repo(),
        context.github,
        context.git,
        invocation.options["skill"],
        invocation.options["bundle"],
    )
    invocation.console.success(f"Opened {url}")


def _review(context: Context, invocation: Invocation) -> None:
    """Pin bundled vendor skills and check the content release."""
    if context.root is None:
        raise CliError("Run this in the content repository.")
    check = bool(invocation.options["check"])
    report = review(context.root, context.github, check=check)
    for vendor, pin in report.reviewed.items():
        invocation.console.info(
            f"{vendor} {pin.tag} ({pin.commit[:12]}): {len(pin.skills)} skill(s)"
        )
    _ = _render_findings(invocation.console, report.findings)
    if report.problems:
        raise CliError("; ".join(report.problems) + ".")
    state = "written" if report.changed and not check else "up to date"
    invocation.console.success(f"{VENDORS_LOCK_FILE} {state}; the release passes review.")


def _add(context: Context, catalog: Catalog, invocation: Invocation) -> None:
    """Add a source's skills or bundles, then sync."""
    options = invocation.options
    report = _workflow(context, catalog).add(
        options["source"], options["skills"], options["bundle"], every=bool(options["all"])
    )
    _render_sync(invocation.console, report)


def _remove(context: Context, catalog: Catalog, invocation: Invocation) -> None:
    """Remove skills, bundles or a source, then sync."""
    options = invocation.options
    workflow = _workflow(context, catalog)
    report = workflow.remove(options["source"], options["skills"], options["bundle"])
    _render_sync(invocation.console, report)


def _vendors(context: Context, catalog: Catalog, invocation: Invocation) -> None:
    """List the allow-listed vendors."""
    vendors = _workflow(context, catalog).vendors()
    table = Table("Vendor", "Repository", "Reviewed", "This root", "About")
    for row in vendors.rows:
        table.add_row(row.name, row.repository, row.reviewed or "—", row.use, row.description)
    invocation.console.print(f"Allow-list of {vendors.repository} {vendors.tag}:")
    invocation.console.print(table)


def _validate(context: Context, catalog: Catalog, invocation: Invocation) -> None:
    """Check the root's own skills against the specification."""
    findings = _workflow(context, catalog).validate()
    if errors := _render_findings(invocation.console, findings):
        raise CliError(f"{errors} skill error(s).")
    invocation.console.success(f"{len(findings)} local skill(s) valid.")


def _new(context: Context, catalog: Catalog, invocation: Invocation) -> None:
    """Create a local skill."""
    name: str = invocation.answers["name"]
    links = _workflow(context, catalog).new(name, str(invocation.answers["description"]))
    invocation.console.success(f"Created {CANONICAL_DIR}/{name}/{SKILL_FILE}.")
    _render_links(invocation.console, links, applied=True)


def _valid_name(value: str) -> str:
    """Validate a skill name."""
    name = value.strip()
    if not is_valid_name(name):
        raise ValueError("Use 1-64 lowercase letters, digits and single inner hyphens.")
    return name


def _render_sync(console: Console, report: SyncReport) -> None:
    """Print a sync report, then fail if it lists problems."""
    verb = {"add": "installed", "update": "updated", "remove": "removed"}
    for change in report.changes:
        console.info(f"{verb[change.kind]} {change.name} ({change.source})")
    for item in report.drift:
        console.error(f"{item.name} ({item.source}) is {item.state}.")
    _render_links(console, report.links, applied=not report.check)
    _ = _render_findings(console, report.findings)
    if report.problems:
        hint = f"; run `{CLI_NAME} skills sync`" if report.check else ""
        raise CliError("; ".join(report.problems) + hint + ".")
    console.success(f"{report.total} skill(s) in step for every harness ({report.local} local).")


def _render_links(console: Console, plan: LinkPlan, *, applied: bool) -> None:
    """Print link changes and strays."""
    verb = {"create": "linked", "replace": "relinked", "remove": "unlinked"}
    for change in plan.changes:
        if applied:
            console.info(f"{verb[change.kind]} {change.path}")
        else:
            console.warning(f"would {change.kind} {change.path}; run `{CLI_NAME} skills sync`")
    for stray in plan.strays:
        console.warning(f"{stray.path}: {stray.reason}")


def _render_findings(console: Console, findings: dict[str, tuple[Finding, ...]]) -> int:
    """Print every finding and return the number of errors."""
    errors = 0
    for name, found in findings.items():
        for finding in found:
            if finding.level == "error":
                errors += 1
                console.error(f"{name}: {finding.message}")
            else:
                console.warning(f"{name}: {finding.message}")
    return errors


def _summary(findings: tuple[Finding, ...]) -> str:
    """Summarise a local skill's findings for the status table."""
    errors = sum(finding.level == "error" for finding in findings)
    warnings = len(findings) - errors
    text = f"[red]{errors} error(s)[/]" if errors else "ok"
    return text + (f", {warnings} warning(s)" if warnings else "")

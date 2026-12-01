"""The init workflow: onboard a repository with a ``graftkit.toml`` and a CI check."""

from __future__ import annotations

from importlib.resources import files
from pathlib import Path
from string import Template

import tomlkit
from cli_interview_kit import CliError

from graftkit import __version__
from graftkit.identity import CLI_NAME, CONFIG_FILE
from graftkit.skills.harness import HarnessName

WORKFLOW = Path(".github") / "workflows" / f"{CLI_NAME}.yml"
"""Where the CI check is written, relative to the root."""


# The root pins this core's version. Skill sources are added afterwards with ``skills add``, which
# resolves them.
def init(
    root: Path,
    harnesses: list[HarnessName],
    content_repository: str | None,
    *,
    workflow: bool,
) -> list[Path]:
    """Write a new root's ``graftkit.toml`` and, optionally, its CI check."""
    targets = [Path(CONFIG_FILE), *([WORKFLOW] if workflow else [])]
    if existing := [str(path) for path in targets if (root / path).exists()]:
        raise CliError(f"These files exist already: {', '.join(existing)}. Nothing was changed.")
    document = tomlkit.document()
    document["cli"] = {"core": __version__}
    if content_repository:
        document["settings"] = {"content_repository": content_repository}
    document["skills"] = {"harnesses": list(harnesses)}
    _ = (root / CONFIG_FILE).write_text(tomlkit.dumps(document), encoding="utf-8")
    if workflow:
        template = (files("graftkit.templates") / "init" / "workflow.yml.tmpl").read_text(
            encoding="utf-8"
        )
        text = Template(template).substitute(cli=CLI_NAME, core=__version__)
        (root / WORKFLOW).parent.mkdir(parents=True, exist_ok=True)
        _ = (root / WORKFLOW).write_text(text, encoding="utf-8")
    return targets

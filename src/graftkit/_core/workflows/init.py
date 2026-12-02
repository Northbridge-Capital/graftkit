"""The init workflow: onboard a repository with a ``graftkit.toml`` and a CI check."""

from __future__ import annotations

from importlib.resources import files
from pathlib import Path
from string import Template

from cli_interview_kit import CliError
from tomlkit import TOMLDocument

from graftkit import __version__
from graftkit._core.identity import CLI_NAME, CONFIG_FILE
from graftkit._core.skills.harness import HarnessName
from graftkit._core.tomlfile import edit_toml
from graftkit._core.workflows.settings import write

WORKFLOW = Path(".github") / "workflows" / f"{CLI_NAME}.yml"
"""Where the CI check is written, relative to the root."""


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

    def start(document: TOMLDocument) -> None:
        """Pin this core and name the harnesses."""
        document["cli"] = {"core": __version__}
        document["skills"] = {"harnesses": list(harnesses)}

    edit_toml(root / CONFIG_FILE, start)
    if content_repository:
        _ = write(root, {"content_repository": content_repository}, "root")
    if workflow:
        template = (files("graftkit._core.templates") / "init" / "workflow.yml.tmpl").read_text(
            encoding="utf-8"
        )
        text = Template(template).substitute(cli=CLI_NAME, core=__version__)
        (root / WORKFLOW).parent.mkdir(parents=True, exist_ok=True)
        _ = (root / WORKFLOW).write_text(text, encoding="utf-8")
    return targets

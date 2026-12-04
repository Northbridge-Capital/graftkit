"""The extension workflow: scaffold a repository's extension in the standard shape.

The templates are ``string.Template`` texts with ``$package`` and ``$cli``.
"""

from __future__ import annotations

import re
from importlib.resources import files
from importlib.resources.abc import Traversable
from pathlib import Path
from string import Template

from cli_interview_kit import CliError
from tomlkit import TOMLDocument

from graftkit import __version__
from graftkit._core.identity import CLI_NAME, CONFIG_FILE
from graftkit._core.project import ENTRY_POINT_GROUP, PROJECT_FILE
from graftkit._core.tomlfile import child_table, edit_toml, names, read_toml, set_names

PACKAGE = re.compile(r"^[A-Za-z_]\w*(\.[A-Za-z_]\w*)*$")
_SUFFIX = ".tmpl"
_CLI_PART = "_cli_"


def default_package(root: Path | None) -> str | None:
    """Return the import name of the root's own project, if its package folder exists."""
    if root is None or not (root / PROJECT_FILE).is_file():
        return None
    # Only a default: a project file that does not read leaves the question without one.
    try:
        project = read_toml(root / PROJECT_FILE)
    except CliError:
        return None
    name = str(project.get("project", {}).get("name", "")).replace("-", "_").replace(".", "_")
    return name if name and package_dir(root, name) is not None else None


def package_dir(root: Path, package: str) -> Path | None:
    """Return the folder of a package, under ``src/`` or at the root."""
    relative = Path(*package.split("."))
    for base in (root / "src", root):
        if (base / relative / "__init__.py").is_file():
            return base / relative
    return None


def scaffold(root: Path, package: str) -> list[Path]:
    """Write an extension in the standard shape and declare it in the root's project."""
    pyproject = root / PROJECT_FILE
    if not pyproject.is_file():
        raise CliError(
            f"An extension lives in the repository's Python project; add {PROJECT_FILE}."
        )
    project_table = read_toml(pyproject).get("project")
    name = project_table.get("name") if isinstance(project_table, dict) else None
    if not isinstance(name, str) or not name:
        raise CliError(f"{PROJECT_FILE} has no [project] name; the extension is declared there.")
    folder = package_dir(root, package)
    if folder is None:
        raise CliError(f"Package `{package}` not found under src/ or the root.")
    targets = {"package": folder, "tests": root / "tests"}
    rendered = {
        targets[top] / rest: Template(text).substitute(package=package, cli=CLI_NAME)
        for top, rest, text in _templates()
    }
    if existing := sorted(path for path in rendered if path.exists()):
        listed = ", ".join(str(path.relative_to(root)) for path in existing)
        raise CliError(f"These files exist already: {listed}. Nothing was changed.")
    for path, text in rendered.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        _ = path.write_text(text, encoding="utf-8")
    _register(pyproject, name, f"{package}.{CLI_NAME}:EXTENSION")
    _unpin_core(root / CONFIG_FILE)
    return sorted(path.relative_to(root) for path in rendered)


def _templates() -> list[tuple[str, Path, str]]:
    """Return every scaffold template as ``(top folder, relative path, text)``."""
    found: list[tuple[str, Path, str]] = []

    def walk(node: Traversable, parts: tuple[str, ...]) -> None:
        """Collect the templates under a folder."""
        for child in node.iterdir():
            if child.is_dir():
                walk(child, (*parts, child.name))
            elif child.name.endswith(_SUFFIX):
                rendered = (*parts[1:], child.name.removesuffix(_SUFFIX))
                path = Path(*(part.replace(_CLI_PART, CLI_NAME) for part in rendered))
                found.append((parts[0], path, child.read_text(encoding="utf-8")))

    base = files("graftkit._core.templates") / "extension"
    for top in base.iterdir():
        if top.is_dir():
            walk(top, (top.name,))
    return sorted(found, key=lambda item: (item[0], str(item[1])))


def _register(pyproject: Path, name: str, target: str) -> None:
    """Add the entry point, named after the project, and this core as a dev dependency."""

    def change(document: TOMLDocument) -> None:
        """Register the entry point and add the dev dependency once."""
        groups = child_table(child_table(document, "project"), "entry-points", super_table=True)
        child_table(groups, ENTRY_POINT_GROUP)[name] = target
        dependency_groups = child_table(document, "dependency-groups")
        dev = names(dependency_groups, "dev")
        if not any(re.split(r"[\s<>=!~;\[]", item)[0] == CLI_NAME for item in dev):
            set_names(dependency_groups, "dev", [*dev, f"{CLI_NAME}~={__version__}"])

    edit_toml(pyproject, change)


def _unpin_core(config: Path) -> None:
    """Remove ``[cli] core`` from graftkit.toml: an extension's core is its own dependency."""

    def change(document: TOMLDocument) -> None:
        """Drop the core pin, and the ``[cli]`` table once it is empty."""
        cli = document.get("cli")
        if cli is None:
            return
        cli.pop("core", None)
        if not cli:
            del document["cli"]

    edit_toml(config, change)

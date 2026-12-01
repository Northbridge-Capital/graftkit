"""The extension workflow: scaffold a repository's extension in the standard shape.

The scaffold is the ``templates/extension`` folder shipped with the core: ``package/`` is
rendered into the repository's package and ``tests/`` into its tests. Files are
``string.Template`` texts with ``$name``, ``$package`` and ``$cli``; ``_cli_`` in a path becomes
the CLI's name. The templates are versioned with the core, and conformance checks
(not template updates) keep older extensions on the standard.
"""

from __future__ import annotations

import re
import tomllib
from importlib.resources import files
from importlib.resources.abc import Traversable
from pathlib import Path
from string import Template
from typing import Any, cast

import tomlkit
from cli_interview_kit import CliError
from tomlkit.items import Table

from graftkit import __version__
from graftkit._core import patterns
from graftkit._core.extension import ENTRY_POINT_GROUP
from graftkit._core.identity import CLI_NAME, CONFIG_FILE

NAME = re.compile(patterns.NAME)
PACKAGE = re.compile(r"^[A-Za-z_]\w*(\.[A-Za-z_]\w*)*$")
_SUFFIX = ".tmpl"
_CLI_PART = "_cli_"


def default_name(root: Path | None) -> str | None:
    """Return the repository folder's name, if it is a valid extension name."""
    if root is None:
        return None
    name = re.sub(r"[^a-z0-9]+", "-", root.name.lower()).strip("-")
    return name if NAME.fullmatch(name) else None


def default_package(root: Path | None) -> str | None:
    """Return the import name of the root's own project, if its package folder exists."""
    if root is None or not (root / "pyproject.toml").is_file():
        return None
    try:
        project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError:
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


def scaffold(root: Path, name: str, package: str) -> list[Path]:
    """Write an extension in the standard shape and register it."""
    pyproject = root / "pyproject.toml"
    if not pyproject.is_file():
        raise CliError("An extension lives in the repository's Python project; add pyproject.toml.")
    try:
        project_table = tomllib.loads(pyproject.read_text(encoding="utf-8")).get("project")
    except tomllib.TOMLDecodeError as error:
        raise CliError(f"pyproject.toml is not valid TOML: {error}.") from error
    if not isinstance(project_table, dict):
        raise CliError("pyproject.toml has no [project] table; the extension registers there.")
    folder = package_dir(root, package)
    if folder is None:
        raise CliError(f"Package `{package}` not found under src/ or the root.")
    targets = {"package": folder, "tests": root / "tests"}
    rendered = {
        targets[top] / rest: Template(text).substitute(name=name, package=package, cli=CLI_NAME)
        for top, rest, text in _templates()
    }
    if existing := sorted(path for path in rendered if path.exists()):
        listed = ", ".join(str(path.relative_to(root)) for path in existing)
        raise CliError(f"These files exist already: {listed}. Nothing was changed.")
    for path, text in rendered.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        _ = path.write_text(text, encoding="utf-8")
    _register(pyproject, name, f"{package}.{CLI_NAME}:EXTENSION")
    _point_root_at(root / CONFIG_FILE, name)
    return sorted(path.relative_to(root) for path in rendered)


def _templates() -> list[tuple[str, Path, str]]:
    """Return every scaffold template as ``(top folder, relative path, text)``."""
    found: list[tuple[str, Path, str]] = []

    def walk(node: Traversable, parts: tuple[str, ...]) -> None:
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
    """Add the entry point, and this core's minor series as a dev dependency, to pyproject.toml."""
    document = tomlkit.parse(pyproject.read_text(encoding="utf-8"))
    project = cast("Table", document["project"])
    if "entry-points" not in project:
        project["entry-points"] = tomlkit.table(is_super_table=True)
    groups = cast("Table", project["entry-points"])
    if ENTRY_POINT_GROUP not in groups:
        groups[ENTRY_POINT_GROUP] = tomlkit.table()
    cast("Table", groups[ENTRY_POINT_GROUP])[name] = target
    if "dependency-groups" not in document:
        document["dependency-groups"] = tomlkit.table()
    dependency_groups = cast("Table", document["dependency-groups"])
    dev = cast("list[Any]", dependency_groups.setdefault("dev", tomlkit.array()))
    if not any(re.split(r"[\s<>=!~;\[]", str(item))[0] == CLI_NAME for item in dev):
        dev.append(f"{CLI_NAME}~={__version__}")
    _ = pyproject.write_text(tomlkit.dumps(document), encoding="utf-8")


def _point_root_at(config: Path, name: str) -> None:
    """Set ``[cli] extension`` in graftkit.toml, replacing a ``core`` pin."""
    document = tomlkit.parse(config.read_text(encoding="utf-8"))
    cli = cast("Table", document.setdefault("cli", tomlkit.table()))
    if "core" in cli:
        del cli["core"]
    cli["extension"] = name
    _ = config.write_text(tomlkit.dumps(document), encoding="utf-8")

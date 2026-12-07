"""Checking a skill folder against the Agent Skills specification and Anthropic's skill limits.

Errors break the specification or the skill's portability; warnings are allowed but worth a
look, such as frontmatter fields only some harnesses understand.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path, PurePosixPath
from typing import Literal

import yaml
from pydantic import Field

from graftkit._core.models import FrozenModel
from graftkit._core.patterns import NAME

SKILL_FILE = "SKILL.md"
NAME_PATTERN = re.compile(NAME)
NAME_MAX = 64
DESCRIPTION_MAX = 1024
COMPATIBILITY_MAX = 500
BODY_MAX_LINES = 500
RESERVED_WORDS = ("anthropic", "claude")
SPEC_FIELDS = frozenset(
    {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
)

_FRONTMATTER = re.compile(r"\A---\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)(.*)\Z", re.DOTALL)
_LINK = re.compile(r"!?\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
_SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")
_NOT_PROSE = re.compile(r"<!--.*?-->|^(```|~~~).*?^\1|`[^`\n]*`", re.DOTALL | re.MULTILINE)
"""HTML comments, fenced code blocks and inline code: links there are examples, not links."""
_NOT_TEXT = re.compile(r"<!--.*?-->|^(```|~~~).*?^\1", re.DOTALL | re.MULTILINE)
"""HTML comments and fenced code blocks: paths there are examples."""
_XML_TAG = re.compile(r"<[^<>\s][^<>]*>")
_REFERENCED = re.compile(r"`((?:references|scripts|assets)/[^`\s<>*]+)`")
"""A file of the skill's standard folders, named in inline code rather than linked."""


Report = Callable[[str], None]
"""Records one finding's message."""


class Finding(FrozenModel):
    """One problem with a skill."""

    skill: str = Field(description="The skill's folder name.")
    level: Literal["error", "warning"] = Field(description="Whether it fails validation.")
    message: str = Field(description="What is wrong, and where.")


def is_valid_name(name: str) -> bool:
    """Whether a name is a valid skill name."""
    return len(name) <= NAME_MAX and NAME_PATTERN.fullmatch(name) is not None


def check_skill(folder: Path) -> list[Finding]:
    """Check one skill folder."""
    skill = folder.name
    findings: list[Finding] = []

    def error(message: str) -> None:
        """Record an error."""
        findings.append(Finding(skill=skill, level="error", message=message))

    def warning(message: str) -> None:
        """Record a warning."""
        findings.append(Finding(skill=skill, level="warning", message=message))

    path = folder / SKILL_FILE
    if not path.is_file():
        error(f"No {SKILL_FILE}.")
        return findings
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as problem:
        error(f"{SKILL_FILE} cannot be read as UTF-8: {problem}.")
        return findings
    match = _FRONTMATTER.match(text)
    if match is None:
        error(f"{SKILL_FILE} must start with YAML frontmatter between `---` lines.")
        return findings
    try:
        loaded: object = yaml.safe_load(match.group(1))
    except yaml.YAMLError as problem:
        error(f"The frontmatter is not valid YAML: {problem}.")
        return findings
    if not isinstance(loaded, dict):
        error("The frontmatter must be a mapping of fields.")
        return findings
    frontmatter: dict[str, object] = {str(key): value for key, value in loaded.items()}
    _check_fields(frontmatter, skill, error, warning)
    body = match.group(2)
    if not body.strip():
        warning("The body after the frontmatter is empty.")
    elif (lines := len(body.splitlines())) > BODY_MAX_LINES:
        warning(
            f"The body has {lines} lines; keep it under {BODY_MAX_LINES} and move detail into "
            "linked files."
        )
    _check_links(folder, body, error, warning)
    _check_referenced(folder, body, warning)
    findings.sort(key=lambda finding: finding.level != "error")
    return findings


def _check_fields(
    frontmatter: dict[str, object],
    skill: str,
    error: Report,
    warning: Report,
) -> None:
    """Check the frontmatter fields the specification defines."""
    name = frontmatter.get("name")
    if not isinstance(name, str) or not name:
        error("`name` is required.")
    elif not is_valid_name(name):
        error(
            f"`name` `{name}` must be 1-{NAME_MAX} lowercase letters, digits and single "
            "inner hyphens."
        )
    elif name != skill:
        error(f"`name` `{name}` must match the folder name `{skill}`.")
    elif reserved := [word for word in RESERVED_WORDS if word in name]:
        error(f"`name` `{name}` must not contain the reserved word `{reserved[0]}`.")
    description = frontmatter.get("description")
    if not isinstance(description, str) or not description.strip():
        error("`description` is required.")
    elif len(description) > DESCRIPTION_MAX:
        error(f"`description` has {len(description)} characters; the limit is {DESCRIPTION_MAX}.")
    for field, value in (("name", name), ("description", description)):
        if isinstance(value, str) and (tag := _XML_TAG.search(value)):
            error(f"`{field}` must not contain XML tags such as `{tag.group()}`.")
    for field in ("license", "allowed-tools"):
        if field in frontmatter and not isinstance(frontmatter[field], str):
            error(f"`{field}` must be a string.")
    compatibility = frontmatter.get("compatibility")
    if compatibility is not None and (
        not isinstance(compatibility, str) or len(compatibility) > COMPATIBILITY_MAX
    ):
        error(f"`compatibility` must be a string of at most {COMPATIBILITY_MAX} characters.")
    metadata = frontmatter.get("metadata")
    if metadata is not None and not (
        isinstance(metadata, dict)
        and all(isinstance(k, str) and isinstance(v, str) for k, v in metadata.items())
    ):
        error("`metadata` must map strings to strings.")
    if extra := sorted(set(frontmatter) - SPEC_FIELDS):
        warning(
            f"Fields outside the specification, which some harnesses ignore: {', '.join(extra)}."
        )


# Skills link to siblings; one a root has not installed is only a warning.
def _check_links(folder: Path, body: str, error: Report, warning: Report) -> None:
    """Check the relative links of a skill's body."""
    skill = folder.resolve()
    skills = skill.parent
    for target in _LINK.findall(_NOT_PROSE.sub("", body)):
        if target.startswith(("#", "/")) or _SCHEME.match(target):
            continue
        relative = PurePosixPath(target.split("#", 1)[0])
        if str(relative) in ("", "."):
            continue
        resolved = (folder / relative).resolve()
        if resolved.is_relative_to(skill):
            if not resolved.exists():
                error(f"Link to `{target}` does not resolve to a file in the skill.")
        elif resolved.is_relative_to(skills) and resolved != skills:
            sibling = resolved.relative_to(skills).parts[0]
            if not (skills / sibling).is_dir():
                warning(f"Link to `{target}` refers to skill `{sibling}`, which is not here.")
            elif not resolved.exists():
                error(f"Link to `{target}` does not resolve to a file in skill `{sibling}`.")
        else:
            error(f"Link to `{target}` points outside the skills folder.")


def _check_referenced(folder: Path, body: str, warning: Report) -> None:
    """Warn about files of the skill's standard folders named in inline code but missing."""
    for target in sorted(set(_REFERENCED.findall(_NOT_TEXT.sub("", body)))):
        if not (folder / PurePosixPath(target)).exists():
            warning(f"`{target}` is named in the body but is not in the skill.")

"""The README convention: a ``## For agents`` section saying what a repository offers others."""

from __future__ import annotations

import re

README_FILE = "README.md"
"""The README the convention reads, at a repository's root."""

FOR_AGENTS = "## For agents"
"""The section's heading."""

LABELS = ("Provides", "Concepts", "Entry points")
"""The section's bullets, in order: what others use, the domain terms, where to start."""

_FENCE = re.compile(r"^\s*(```|~~~)")
_NEXT_SECTION = re.compile(r"^#{1,2} ")
_BULLET = re.compile(r"^[-*] (?:\*\*(?P<label>[^*]+):\*\*)?")


def for_agents(text: str) -> str | None:
    """Return a README's For agents section without its heading, or None when it has none."""
    section: list[str] | None = None
    fenced = False
    for line in text.splitlines():
        if _FENCE.match(line):
            fenced = not fenced
        elif not fenced and section is None and line.rstrip() == FOR_AGENTS:
            section = []
            continue
        elif not fenced and section is not None and _NEXT_SECTION.match(line):
            break
        if section is not None:
            section.append(line)
    if section is None:
        return None
    return "\n".join(section).strip() or None


def convention_problem(readme: str | None) -> str | None:
    """Return how a README departs from the For agents convention, or None when it follows it."""
    if readme is None:
        return f"no {README_FILE}"
    section = for_agents(readme)
    if section is None:
        return f"no `{FOR_AGENTS}` section, so the organisation's map cannot say what this offers"
    labels = tuple(
        match["label"] for line in section.splitlines() if (match := _BULLET.match(line))
    )
    if labels != LABELS:
        wanted = ", ".join(f"**{label}:**" for label in LABELS)
        return f"the `{FOR_AGENTS}` section should hold exactly these bullets: {wanted}"
    return None

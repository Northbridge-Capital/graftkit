"""The README convention: a ``## For agents`` section saying what a repository offers others."""

from __future__ import annotations

import re

README_FILE = "README.md"
"""The README the convention reads, at a repository's root."""

FOR_AGENTS = "## For agents"
"""The section's heading."""

_FENCE = re.compile(r"^\s*(```|~~~)")
_NEXT_SECTION = re.compile(r"^#{1,2} ")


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

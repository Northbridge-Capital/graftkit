"""The harnesses a root's skills can serve, and the skill folder each one reads.

This table is the one place that knows where harnesses look. Adding a harness is a row here and
its name in ``HarnessName``, which config validation needs as a type; a test keeps them equal.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

CANONICAL_DIR = ".agents/skills"
"""Where every skill's files live, relative to the root."""

HarnessName = Literal["claude", "codex", "copilot", "cursor", "opencode", "pi"]


class Harness(BaseModel):
    """One coding-agent harness."""

    model_config = ConfigDict(frozen=True)

    name: HarnessName = Field(description="The name used in graftkit.toml.")
    title: str = Field(description="The product name, for messages.")
    link_dir: str | None = Field(
        description=(
            "The project folder the harness reads skills from when it does not read "
            "CANONICAL_DIR; None when it reads CANONICAL_DIR natively."
        )
    )


HARNESSES: dict[HarnessName, Harness] = {
    harness.name: harness
    for harness in (
        Harness(name="claude", title="Claude Code", link_dir=".claude/skills"),
        Harness(name="codex", title="OpenAI Codex", link_dir=None),
        Harness(name="copilot", title="GitHub Copilot", link_dir=None),
        Harness(name="cursor", title="Cursor", link_dir=None),
        Harness(name="opencode", title="opencode", link_dir=None),
        Harness(name="pi", title="pi", link_dir=None),
    )
}

LINK_DIRS: tuple[str, ...] = tuple(
    sorted({harness.link_dir for harness in HARNESSES.values() if harness.link_dir is not None})
)
"""Every folder the tool may keep links in, whether or not a root uses it."""

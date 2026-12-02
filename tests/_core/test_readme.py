"""The README convention: the ``## For agents`` section."""

from __future__ import annotations

from graftkit._core.readme import for_agents

SECTION = "- **Provides:** shared tools.\n- **Concepts:** bundles.\n- **Entry points:** `cli.py`."


def test_for_agents_returns_the_section_up_to_the_next_heading() -> None:
    readme = f"# tools\n\n## For agents\n\n{SECTION}\n\n### Detail\n\nMore.\n\n## Install\n"
    assert for_agents(readme) == f"{SECTION}\n\n### Detail\n\nMore."


def test_for_agents_ignores_a_heading_inside_a_code_block() -> None:
    example = "```markdown\n## For agents\n\nAn example.\n```"
    readme = f"# tools\n\n{example}\n\n## For agents\n\n{SECTION}\n"
    assert for_agents(readme) == SECTION


def test_for_agents_keeps_a_code_block_inside_the_section() -> None:
    readme = "## For agents\n\n```bash\n## not a heading\n```\n\n## Next\n"
    assert for_agents(readme) == "```bash\n## not a heading\n```"


def test_a_readme_without_the_section_or_with_it_empty_has_none() -> None:
    assert for_agents("# tools\n\n## Install\n") is None
    assert for_agents("# tools\n\n## For agents\n\n## Install\n") is None

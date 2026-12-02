"""The README convention: the ``## For agents`` section."""

from __future__ import annotations

import pytest

from graftkit._core.readme import convention_problem, for_agents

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


def test_a_readme_with_the_three_bullets_follows_the_convention() -> None:
    assert convention_problem(f"# tools\n\n## For agents\n\n{SECTION}\n") is None


@pytest.mark.parametrize(
    ("readme", "problem"),
    [
        (None, "no README.md"),
        ("# tools\n", "no `## For agents` section"),
        ("## For agents\n\n- **Provides:** x.\n- **Entry points:** y.\n", "exactly these bullets"),
        (f"## For agents\n\n{SECTION}\n- Also this.\n", "exactly these bullets"),
    ],
)
def test_a_readme_that_departs_from_the_convention_says_how(
    readme: str | None, problem: str
) -> None:
    found = convention_problem(readme)
    assert found is not None
    assert problem in found

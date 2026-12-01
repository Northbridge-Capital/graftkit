"""Reading and validating ``graftkit.toml``."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from cli_interview_kit import CliError

from graftkit._core.config import load_config


def test_extension_root(graftkit_root: Callable[[str], Path]) -> None:
    root = graftkit_root('[cli]\nextension = "acme"\n')
    config = load_config(root)
    assert config.cli.extension == "acme"
    assert config.cli.core is None
    assert config.skills is None


def test_core_root_with_skills(graftkit_root: Callable[[str], Path]) -> None:
    root = graftkit_root('[cli]\ncore = "1.2.3"\n\n[skills]\nharnesses = ["claude"]\n')
    config = load_config(root)
    assert config.cli.core == "1.2.3"
    assert config.skills is not None
    assert config.skills.harnesses == ("claude",)
    assert config.skills.sources == {}


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("[cli]\n", "exactly one of"),
        ('[cli]\ncore = "1.0.0"\nextension = "acme"\n', "exactly one of"),
        ('[cli]\ncore = "v1.0.0"\n', "cli.core"),
        ('[cli]\nextension = "pkg.cli:EXTENSION"\n', "cli.extension"),
        ('[cli]\ncore = "1.0.0"\nunknown = 1\n', "cli.unknown"),
        ('[cli]\ncore = "1.0.0"\n[other]\n', "other"),
        ("", "cli: Field required"),
        ('[cli]\ncore = "1.0.0"\n[skills]\nharnesses = ["vim"]\n', "skills.harnesses.0"),
    ],
)
def test_invalid(graftkit_root: Callable[[str], Path], content: str, message: str) -> None:
    root = graftkit_root(content)
    with pytest.raises(CliError, match=message):
        _ = load_config(root)


def test_not_toml(graftkit_root: Callable[[str], Path]) -> None:
    root = graftkit_root("[cli\n")
    with pytest.raises(CliError, match="not valid TOML"):
        _ = load_config(root)


def test_unreadable(tmp_path: Path) -> None:
    with pytest.raises(CliError, match="Cannot read"):
        _ = load_config(tmp_path)


@pytest.mark.parametrize(
    ("sources", "message"),
    [
        ('[skills.sources.acme]\nversion = "v1"\n', "need `\\[skills.sources.shared\\]`"),
        ('[skills.sources.Bad]\nversion = "v1"\n', "invalid source names: Bad"),
        (
            '[skills.sources.shared]\nversion = "v1"\nbundles = ["A"]\n',
            "`bundles` has invalid",
        ),
        (
            '[skills.sources.shared]\nversion = "v1"\nskills = ["a", "a"]\n',
            "lists a name twice",
        ),
        ('[skills.sources.shared]\nversion = "v1"\nexclude = ["a/b/c"]\n', "`exclude` has"),
        (
            '[skills.sources.shared]\nversion = "v1"\n[skills.sources.x]\nversion = "v1"\n'
            'skills = ["*", "a"]\n',
            "`\\*` must be the only entry",
        ),
        (
            '[skills.sources.shared]\nversion = "v1"\n[skills.sources.x]\nversion = "v1"\n'
            'skills = ["a"]\nexclude = ["b"]\n',
            "`exclude` needs",
        ),
        ('[skills.sources.shared]\nversion = "../x"\n', "version"),
        ("[skills]\nsources = 3\n", "sources"),
    ],
)
def test_invalid_sources(graftkit_root: Callable[[str], Path], sources: str, message: str) -> None:
    header = '[cli]\ncore = "1.0.0"\n'
    content = header + (sources if sources.startswith("[skills]") else f"[skills]\n{sources}")
    with pytest.raises(CliError, match=message):
        _ = load_config(graftkit_root(content))

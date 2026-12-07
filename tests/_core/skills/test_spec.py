"""Checking skills against the Agent Skills specification."""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from graftkit._core.skills.spec import check_skill, is_valid_name


def _skill(parent: Path, name: str, text: str, files: tuple[str, ...] = ()) -> Path:
    folder = parent / name
    folder.mkdir(parents=True)
    _ = (folder / "SKILL.md").write_text(textwrap.dedent(text), encoding="utf-8")
    for file in files:
        (folder / file).parent.mkdir(parents=True, exist_ok=True)
        _ = (folder / file).write_text("x", encoding="utf-8")
    return folder


def _messages(folder: Path) -> list[tuple[str, str]]:
    return [(finding.level, finding.message) for finding in check_skill(folder)]


VALID = """\
    ---
    name: {name}
    description: Use when testing.
    license: MIT
    compatibility: Any harness.
    allowed-tools: Read
    metadata:
      version: "1.0"
    ---

    # Body

    See [details](references/details.md#part), [site](https://example.com),
    [anchor](#body) and [sibling](../other/SKILL.md).
    """


@pytest.mark.parametrize(
    ("name", "valid"),
    [
        ("git-commit", True),
        ("a1", True),
        ("Git", False),
        ("-a", False),
        ("a--b", False),
        ("a-", False),
        ("a" * 65, False),
    ],
)
def test_names(name: str, valid: bool) -> None:
    assert is_valid_name(name) is valid


def test_valid_skill(tmp_path: Path) -> None:
    _ = _skill(tmp_path, "other", VALID.format(name="other"), ("references/details.md",))
    folder = _skill(tmp_path, "good", VALID.format(name="good"), ("references/details.md",))
    assert _messages(folder) == []


def test_missing_sibling_is_a_warning(tmp_path: Path) -> None:
    folder = _skill(tmp_path, "good", VALID.format(name="good"), ("references/details.md",))
    assert _messages(folder) == [
        (
            "warning",
            "Link to `../other/SKILL.md` refers to skill `other`, which is not here.",
        )
    ]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("no frontmatter\n", "must start with YAML frontmatter"),
        ("---\n: [\n---\n", "not valid YAML"),
        ("---\n- a list\n---\nbody\n", "must be a mapping"),
        ("---\ndescription: d\n---\nbody\n", "`name` is required"),
        ("---\nname: Bad_Name\ndescription: d\n---\nbody\n", "lowercase letters"),
        ("---\nname: other\ndescription: d\n---\nbody\n", "must match the folder name"),
        ("---\nname: s\n---\nbody\n", "`description` is required"),
        (f"---\nname: s\ndescription: {'x' * 1025}\n---\nbody\n", "the limit is 1024"),
        ("---\nname: s\ndescription: d\nlicense: 3\n---\nbody\n", "`license` must be a string"),
        ("---\nname: s\ndescription: d\ncompatibility: 3\n---\nbody\n", "`compatibility`"),
        ("---\nname: s\ndescription: d\nmetadata: {a: 1}\n---\nbody\n", "`metadata` must map"),
        ("---\nname: s\ndescription: d\n---\n[x](missing.md)\n", "does not resolve to a file"),
        ("---\nname: s\ndescription: d\n---\n[x](../../outside.md)\n", "points outside"),
        ("---\nname: s\ndescription: d\n---\n[x](../)\n", "points outside"),
        ("---\nname: s\ndescription: d\n---\n[x](../t/none.md)\n", "in skill `t`"),
        ("---\nname: claude-s\ndescription: d\n---\nbody\n", "the folder name"),
        ("---\nname: s\ndescription: Edit <provider>/x.\n---\nbody\n", "`<provider>`"),
    ],
)
def test_errors(tmp_path: Path, text: str, expected: str) -> None:
    (tmp_path / "skills" / "t").mkdir(parents=True)
    folder = _skill(tmp_path / "skills", "s", text)
    errors = [message for level, message in _messages(folder) if level == "error"]
    assert any(expected in message for message in errors), errors


def test_warnings_and_ignored_links(tmp_path: Path) -> None:
    text = """\
        ---
        name: s
        description: d
        parent: other
        ---
        <!-- [example](missing.md) -->
        `[code](missing.md)`

        ```
        [fenced](missing.md)
        ```
        [here](.)
        """
    assert _messages(_skill(tmp_path, "s", text)) == [
        ("warning", "Fields outside the specification, which some harnesses ignore: parent.")
    ]


def test_empty_body(tmp_path: Path) -> None:
    folder = _skill(tmp_path, "s", "---\nname: s\ndescription: d\n---\n")
    assert _messages(folder) == [("warning", "The body after the frontmatter is empty.")]


def test_no_skill_file(tmp_path: Path) -> None:
    (tmp_path / "s").mkdir()
    assert _messages(tmp_path / "s") == [("error", "No SKILL.md.")]


def test_not_utf8(tmp_path: Path) -> None:
    (tmp_path / "s").mkdir()
    _ = (tmp_path / "s" / "SKILL.md").write_bytes(b"\xff\xfe\x00")
    assert "cannot be read as UTF-8" in _messages(tmp_path / "s")[0][1]


def test_a_reserved_word_in_the_name_is_an_error(tmp_path: Path) -> None:
    folder = _skill(tmp_path, "claude-tips", "---\nname: claude-tips\ndescription: d\n---\nb\n")
    assert _messages(folder) == [
        ("error", "`name` `claude-tips` must not contain the reserved word `claude`.")
    ]


def test_a_long_body_is_a_warning(tmp_path: Path) -> None:
    body = "line\n" * 501
    folder = _skill(tmp_path, "s", f"---\nname: s\ndescription: d\n---\n{body}")
    assert _messages(folder) == [
        (
            "warning",
            "The body has 501 lines; keep it under 500 and move detail into linked files.",
        )
    ]


def test_a_named_reference_must_exist(tmp_path: Path) -> None:
    text = """\
        ---
        name: s
        description: d
        ---
        Read `references/here.md` and `references/gone.md`, not `workflows/<x>/a.py`.

        ```
        `scripts/example.py`
        ```
        """
    folder = _skill(tmp_path, "s", text, ("references/here.md",))
    assert _messages(folder) == [
        ("warning", "`references/gone.md` is named in the body but is not in the skill.")
    ]

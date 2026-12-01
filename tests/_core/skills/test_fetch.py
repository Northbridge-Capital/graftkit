"""Reading GitHub through ``gh api``: answers, errors, the archive cache and tar safety."""

from __future__ import annotations

import io
import subprocess
import tarfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from cli_interview_kit import CliError

from graftkit._core.skills import fetch
from graftkit._core.skills.fetch import GitHubCLI, select_files

SHA = "a" * 40


def _tarball(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for path, data in {**files, "../evil": b"x", "a\\..\\..\\evil": b"x"}.items():
            info = tarfile.TarInfo(f"top/{path}")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        folder = tarfile.TarInfo("top/folder")
        folder.type = tarfile.DIRTYPE
        tar.addfile(folder)
    return buffer.getvalue()


class FakeGh:
    """Stands in for `gh api`, answering by endpoint."""

    def __init__(self, answers: dict[str, tuple[int, bytes, bytes]]) -> None:
        self.answers = answers
        self.calls: list[list[str]] = []

    def __call__(self, command: Sequence[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        self.calls.append(list(command))
        code, out, err = self.answers[command[2]]
        return subprocess.CompletedProcess(list(command), code, stdout=out, stderr=err)


@pytest.fixture
def gh(monkeypatch: pytest.MonkeyPatch) -> FakeGh:
    fake = FakeGh(
        {
            "repos/o/r/releases/latest": (0, b"v2\n", b""),
            "repos/o/r/commits/v2": (0, f"{SHA}\n".encode(), b""),
            "repos/o/r/commits/v-bad": (0, b"<html>not json</html>\n", b""),
            f"repos/o/r/tarball/{SHA}": (
                0,
                _tarball({"skills/a/SKILL.md": b"a", "LICENSE": b"l"}),
                b"",
            ),
            "repos/o/r/commits/v404": (1, b"{}", b"gh: Not Found (HTTP 404)"),
            "repos/o/r/commits/v403": (1, b"", b"gh: API rate limit exceeded (HTTP 403)"),
            "repos/o/r/commits/v500": (1, b"", b"gh: Server Error (HTTP 500)"),
            "repos/o/none/releases/latest": (0, b"\n", b""),
        }
    )
    monkeypatch.setattr(fetch.shutil, "which", lambda name: "/usr/bin/gh")
    monkeypatch.setattr(fetch.subprocess, "run", fake)
    return fake


def test_answers_through_gh_api(
    gh: FakeGh, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(fetch.CACHE_ENV, str(tmp_path))
    github = GitHubCLI()
    assert github.latest_release("o/r") == "v2"
    assert github.resolve("o/r", "v2") == SHA
    assert github.files("o/r", SHA, ("skills",)) == {"skills/a/SKILL.md": b"a"}
    assert github.files("o/r", SHA, ("",)) == {"LICENSE": b"l"}
    assert len(gh.calls) == 3
    assert (tmp_path / "o__r" / f"{SHA}.tar.gz").is_file()
    # A new process reads the archive from the cache, without asking GitHub.
    assert GitHubCLI().files("o/r", SHA, ("",)) == {"LICENSE": b"l"}
    assert len(gh.calls) == 3
    assert gh.calls[1] == [
        "/usr/bin/gh",
        "api",
        "repos/o/r/commits/v2",
        "-H",
        "Accept: application/vnd.github.sha",
    ]


@pytest.mark.usefixtures("gh")
@pytest.mark.parametrize(
    ("tag", "message"),
    [
        ("v404", r"HTTP 404\) \(does it exist, and can your `gh` login read it\?\)"),
        ("v403", "rate limited"),
        ("v500", r"HTTP 500\)\.$"),
    ],
)
def test_errors(tag: str, message: str) -> None:
    with pytest.raises(CliError, match=message):
        _ = GitHubCLI().resolve("o/r", tag)


@pytest.mark.usefixtures("gh")
def test_no_release() -> None:
    with pytest.raises(CliError, match="has no release"):
        _ = GitHubCLI().latest_release("o/none")


def test_cache_location_and_failures(
    gh: FakeGh, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(fetch.CACHE_ENV, str(tmp_path / "c"))
    assert fetch.default_cache_dir() == tmp_path / "c"
    monkeypatch.delenv(fetch.CACHE_ENV)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    assert fetch.default_cache_dir() == tmp_path / "graftkit"
    monkeypatch.delenv("XDG_CACHE_HOME")
    assert fetch.default_cache_dir() == Path.home() / ".cache" / "graftkit"
    blocked = tmp_path / "file"
    _ = blocked.write_text("not a folder")
    # A cache that cannot be written only costs a download next time.
    monkeypatch.setenv(fetch.CACHE_ENV, str(blocked))
    assert GitHubCLI().files("o/r", SHA, ("",)) == {"LICENSE": b"l"}


@pytest.mark.usefixtures("gh")
def test_an_answer_that_is_not_a_commit_is_refused() -> None:
    with pytest.raises(CliError, match="not a commit"):
        _ = GitHubCLI().resolve("o/r", "v-bad")


def test_gh_missing_or_broken(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fetch.shutil, "which", lambda name: None)
    with pytest.raises(CliError, match="Install the GitHub CLI"):
        _ = GitHubCLI().resolve("o/r", "v1")
    monkeypatch.setattr(fetch.shutil, "which", lambda name: "/usr/bin/gh")

    def broken(*args: object, **kwargs: object) -> None:
        raise OSError("exec format error")

    monkeypatch.setattr(fetch.subprocess, "run", broken)
    with pytest.raises(CliError, match="did not run"):
        _ = GitHubCLI().resolve("o/r", "v1")


def test_select_files() -> None:
    files = {
        "a.md": b"1",
        "skills/x/SKILL.md": b"2",
        "skillsx/y": b"3",
        "LICENSE": b"4",
    }
    assert select_files(files, ("skills", "LICENSE")) == {
        "skills/x/SKILL.md": b"2",
        "LICENSE": b"4",
    }

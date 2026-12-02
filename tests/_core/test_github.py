"""Reading GitHub through ``gh``: answers, errors, the archive cache and tar safety."""

from __future__ import annotations

import io
import json
import re
import shutil
import subprocess
import tarfile
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pytest
from cli_interview_kit import CliError

from graftkit._core import github
from graftkit._core.github import GitHubCLI, json_fields, select_files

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
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/gh")
    monkeypatch.setattr(subprocess, "run", fake)
    return fake


def test_answers_through_gh_api(
    gh: FakeGh, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(github.CACHE_ENV, str(tmp_path))
    cli = GitHubCLI()
    assert cli.latest_release("o/r") == "v2"
    assert cli.resolve("o/r", "v2") == SHA
    assert cli.files("o/r", SHA, ("skills",)) == {"skills/a/SKILL.md": b"a"}
    assert cli.files("o/r", SHA, ("",)) == {"LICENSE": b"l"}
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
    monkeypatch.setenv(github.CACHE_ENV, str(tmp_path / "c"))
    assert github.default_cache_dir() == tmp_path / "c"
    monkeypatch.delenv(github.CACHE_ENV)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    assert github.default_cache_dir() == tmp_path / "graftkit"
    monkeypatch.delenv("XDG_CACHE_HOME")
    assert github.default_cache_dir() == Path.home() / ".cache" / "graftkit"
    blocked = tmp_path / "file"
    _ = blocked.write_text("not a folder")
    # A cache that cannot be written only costs a download next time.
    monkeypatch.setenv(github.CACHE_ENV, str(blocked))
    assert GitHubCLI().files("o/r", SHA, ("",)) == {"LICENSE": b"l"}


@pytest.mark.usefixtures("gh")
def test_an_answer_that_is_not_a_commit_is_refused() -> None:
    with pytest.raises(CliError, match="not a commit"):
        _ = GitHubCLI().resolve("o/r", "v-bad")


def test_gh_missing_or_broken(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(CliError, match="Install the GitHub CLI"):
        _ = GitHubCLI().resolve("o/r", "v1")
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/gh")

    def broken(*args: object, **kwargs: object) -> None:
        raise OSError("exec format error")

    monkeypatch.setattr(subprocess, "run", broken)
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


def _node(
    name: str,
    *,
    permission: str | None = "READ",
    head: str | None = SHA,
    readme: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "name": name,
        "description": None if name == "b" else f"About {name}.",
        "archived": name == "b",
        "permission": permission,
        "topics": {"nodes": [{"topic": {"name": "cli"}}]},
        "head": {"branch": "main", "target": {"commit": head}} if head else None,
        "readme": readme,
        "skill": None,
    }


def _page(nodes: list[dict[str, Any]], cursor: str | None) -> bytes:
    page = {"more": cursor is not None, "cursor": cursor}
    repositories = {"page": page, "nodes": nodes}
    return json.dumps({"data": {"organization": {"repositories": repositories}}}).encode()


def _answering(
    monkeypatch: pytest.MonkeyPatch, answer: Callable[[list[str]], bytes]
) -> list[list[str]]:
    calls: list[list[str]] = []

    def run(command: Sequence[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        calls.append(list(command))
        return subprocess.CompletedProcess(
            list(command), 0, stdout=answer(list(command)), stderr=b""
        )

    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/gh")
    monkeypatch.setattr(subprocess, "run", run)
    return calls


def test_organisation_repositories_page_through_graphql(monkeypatch: pytest.MonkeyPatch) -> None:
    def answer(command: list[str]) -> bytes:
        if "cursor=next" in command:
            return _page([_node("c", permission=None, head=None, readme={})], None)
        readme = {"text": "# a", "truncated": False}
        return _page([_node("a", permission="ADMIN", readme=readme), _node("b")], "next")

    calls = _answering(monkeypatch, answer)
    snapshots = GitHubCLI().organisation_repositories("acme", files=True)
    found = [snapshot.repository for snapshot in snapshots]
    assert [(r.name, r.permission, r.archived, r.branch, r.commit) for r in found] == [
        ("a", "ADMIN", False, "main", SHA),
        ("b", "READ", True, "main", SHA),
        ("c", None, False, None, None),
    ]
    assert found[0].description == "About a."
    assert found[1].description == ""
    assert found[0].topics == ("cli",)
    assert [(s.readme, s.skill) for s in snapshots] == [("# a", None), (None, None), (None, None)]
    assert [call[2] for call in calls] == ["graphql", "graphql"]
    assert "organisation=acme" in calls[0]
    assert "files=true" in calls[0]
    assert not any(arg.startswith("cursor=") for arg in calls[0])


def test_files_are_left_out_unless_asked_for(monkeypatch: pytest.MonkeyPatch) -> None:
    node = {key: value for key, value in _node("a").items() if key not in ("readme", "skill")}
    calls = _answering(monkeypatch, lambda command: _page([node], None))
    found = GitHubCLI().organisation_repositories("acme", files=False)
    assert (found[0].readme, found[0].skill) == (None, None)
    assert "files=false" in calls[0]


def test_a_page_that_says_more_follow_but_not_where_fails_loudly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    answer = {
        "data": {
            "organization": {
                "repositories": {"page": {"more": True, "cursor": None}, "nodes": [_node("a")]}
            }
        }
    }
    _ = _answering(monkeypatch, lambda command: json.dumps(answer).encode())
    with pytest.raises(CliError, match="more of acme's repositories follow, but not where"):
        _ = GitHubCLI().organisation_repositories("acme", files=False)


@pytest.mark.parametrize("name", [".", "..", "a b", "a/b"])
def test_a_repository_name_that_is_not_one_fails_loudly(
    monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    _ = _answering(monkeypatch, lambda command: _page([_node(name)], None))
    with pytest.raises(CliError, match="was not understood"):
        _ = GitHubCLI().organisation_repositories("acme", files=False)


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        (
            b'{"data": {"organization": null}, "errors": [{"type": "NOT_FOUND", '
            b'"message": "Could not resolve to an Organization."}]}',
            "Could not resolve",
        ),
        (b'{"data": {"organization": null}}', "No organisation `acme` is visible"),
        (b"<html>not json</html>", "was not understood"),
    ],
)
def test_an_unexpected_organisation_answer_fails_loudly(
    monkeypatch: pytest.MonkeyPatch, raw: bytes, message: str
) -> None:
    _ = _answering(monkeypatch, lambda command: raw)
    with pytest.raises(CliError, match=message):
        _ = GitHubCLI().organisation_repositories("acme", files=False)


def test_a_file_github_cut_short_fails_loudly(monkeypatch: pytest.MonkeyPatch) -> None:
    readme = {"text": "# a, in part", "truncated": True}
    _ = _answering(monkeypatch, lambda command: _page([_node("a", readme=readme)], None))
    with pytest.raises(CliError, match=r"GitHub cut a's README\.md short"):
        _ = GitHubCLI().organisation_repositories("acme", files=True)


def _hit(repository: str, path: str, *fragments: str) -> dict[str, Any]:
    return {
        "repository": {"nameWithOwner": f"acme/{repository}", "isPrivate": True},
        "path": path,
        "url": f"https://github.com/acme/{repository}/blob/{SHA}/{path}",
        "textMatches": [{"fragment": f, "matches": [], "type": "FileContent"} for f in fragments],
    }


def test_search_code_runs_gh_search_and_reads_its_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    answer = json.dumps([_hit("tools", "cli.py", "def deploy():", "deploy()")]).encode()
    calls = _answering(monkeypatch, lambda command: answer)
    found = GitHubCLI().search_code("acme", "-deploy", "tools", 5)
    assert [(m.repository, m.path, m.fragments) for m in found] == [
        ("tools", "cli.py", ("def deploy():", "deploy()"))
    ]
    assert found[0].url == f"https://github.com/acme/tools/blob/{SHA}/cli.py"
    assert calls[0][1:9] == [
        "search",
        "code",
        "--owner",
        "acme",
        "--repo",
        "acme/tools",
        "--limit",
        "5",
    ]
    assert calls[0][-2:] == ["--", "-deploy"]
    _ = GitHubCLI().search_code("acme", "x", None, 30)
    assert "--repo" not in calls[1]


def test_a_search_answer_that_does_not_parse_fails_loudly(monkeypatch: pytest.MonkeyPatch) -> None:
    _ = _answering(monkeypatch, lambda command: b'[{"path": "cli.py"}]')
    with pytest.raises(CliError, match="search answer was not understood"):
        _ = GitHubCLI().search_code("acme", "x", None, 30)


def test_a_failed_search_says_which_command_and_why(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(command: Sequence[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        error = b"HTTP 403: API rate limit exceeded for user ID 1."
        return subprocess.CompletedProcess(list(command), 1, stdout=b"", stderr=error)

    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/gh")
    monkeypatch.setattr(subprocess, "run", refuse)
    with pytest.raises(CliError, match=r"`gh search code` failed: .*\(rate limited"):
        _ = GitHubCLI().search_code("acme", "x", None, 30)


def test_the_query_asks_for_exactly_the_fields_a_repository_node_has() -> None:
    nodes = github._REPOSITORIES_QUERY.split("nodes {", 1)[1]
    depth, selected = 0, []
    for line in nodes.splitlines():
        if depth == 0 and (word := re.match(r"\s*(\w+)", line)):
            selected.append(word.group(1))
        depth += line.count("{") - line.count("}")
        if depth < 0:
            break
    assert set(selected) == set(github._Node.model_fields)


def test_json_fields_are_the_model_s_aliases() -> None:
    assert json_fields(github._Hit) == "repository,path,url,textMatches"

"""Stand-ins for gh, uv and uvx in the scenarios: offline, and logging each call.

``FAKE_LOG`` is the file each call is appended to; ``FAKE_GRAFTKIT`` the graftkit to run.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

OLD_CORE = "0.1.0"
"""The version the fake ``uvx`` pretends to run: from before the ``org`` and ``config`` commands."""
_OLD_COMMANDS = ("describe", "doctor", "extension", "init", "skills")
_REPOSITORIES = ("site", "tools")


def gh() -> int:
    """Answer what graftkit asks the GitHub CLI: login, the organisation's repositories, clones."""
    args = _logged("gh")
    if args[:2] == ["auth", "status"]:
        print("Logged in to github.com (fake)")
        return 0
    if args[:2] == ["api", "graphql"]:
        print(json.dumps({"data": {"organization": {"repositories": _page()}}}))
        return 0
    if args[:2] == ["repo", "clone"]:
        (Path(args[3]) / ".git").mkdir(parents=True)
        return 0
    print(f"fake gh does not know: {args}", file=sys.stderr)
    return 1


def uv() -> int:
    """Report a version, or run a root's extension as ``uv run --project ROOT graftkit`` would."""
    args = _logged("uv")
    if args == ["--version"]:
        print("uv 0.0.0 (fake)")
        return 0
    return _graftkit(args[args.index("graftkit") + 1 :])


def uvx() -> int:
    """Run an older core, as ``uvx --from graftkit==X`` would: without its newer commands."""
    args = _logged("uvx")
    rest = args[args.index("graftkit", args.index("--from") + 2) + 1 :]
    if rest == ["--version"]:
        print(f"graftkit {OLD_CORE}")
        return 0
    if rest and rest[0] not in _OLD_COMMANDS:
        print(f"graftkit: error: argument command: invalid choice: '{rest[0]}'", file=sys.stderr)
        return 2
    return 0


def _logged(program: str) -> list[str]:
    """Return the arguments, after appending the call to the log."""
    args = sys.argv[1:]
    with Path(os.environ["FAKE_LOG"]).open("a", encoding="utf-8") as log:
        _ = log.write(json.dumps([program, *args]) + "\n")
    return args


def _graftkit(args: list[str]) -> int:
    """Run the installed graftkit with the arguments, in this environment."""
    return subprocess.run([os.environ["FAKE_GRAFTKIT"], *args], check=False).returncode


def _page() -> dict[str, object]:
    """Return one page of the organisation's repositories, as GitHub's GraphQL returns it."""
    nodes = [
        {
            "name": name,
            "description": f"The {name}.",
            "archived": False,
            "permission": "WRITE",
            "topics": {"nodes": []},
            "head": {"branch": "main", "target": {"commit": "0" * 40}},
        }
        for name in _REPOSITORIES
    ]
    return {"page": {"more": False, "cursor": None}, "nodes": nodes}

"""End to end: the installed ``graftkit`` in each place a person or an agent runs it.

The wheel is built and installed once per test process; gh, uv and uvx are offline stand-ins.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from graftkit import __version__

REPOSITORY = Path(__file__).parents[2]
FAKE_TOOLS = Path(__file__).parent / "fake_tools"
OLD_CORE = "0.1.0"

EXTENSION_MODULE = """
from cli_interview_kit import Command
from graftkit import Extension


def commands(repo):
    def hello(invocation):
        invocation.console.print(f"hello from {repo.root.name}")

    return (Command(name="hello", help="Say hello.", run=hello),)


EXTENSION = Extension(name="acme", commands=commands)
"""


@pytest.fixture(scope="session")
def scripts(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Build the wheel, install it and the stand-ins in a new environment; return its scripts."""
    folder = tmp_path_factory.mktemp("installed")
    uv = shutil.which("uv")
    assert uv is not None, "the scenarios need uv"

    def run_uv(*args: str) -> None:
        """Run uv, failing the session with its output if it fails."""
        done = subprocess.run([uv, *args], cwd=REPOSITORY, capture_output=True, text=True)
        assert done.returncode == 0, done.stderr

    run_uv("build", "--quiet", "--wheel", "--out-dir", str(folder / "dist"), str(REPOSITORY))
    requirements = str(folder / "requirements.txt")
    run_uv(
        "export",
        "--quiet",
        "--frozen",
        "--no-dev",
        "--no-emit-project",
        "--no-hashes",
        "-o",
        requirements,
    )
    run_uv("venv", "--quiet", str(folder / "venv"), "--python", sys.executable)
    [wheel] = (folder / "dist").glob("*.whl")
    environment = str(folder / "venv")
    run_uv(
        "pip",
        "install",
        "--quiet",
        "--python",
        environment,
        "-r",
        requirements,
        str(wheel),
        str(FAKE_TOOLS),
    )
    return folder / "venv" / ("Scripts" if sys.platform == "win32" else "bin")


class World:
    """The places graftkit runs in, the environment it runs with, and what the stand-ins saw."""

    def __init__(self, folder: Path, scripts: Path) -> None:
        graftkit = shutil.which("graftkit", path=str(scripts))
        assert graftkit is not None
        self.graftkit = graftkit
        self.log = folder / "calls.jsonl"
        site = folder / "site"
        self.places = {
            "outside": _folder(folder / "outside"),
            "root": _repository(folder / "repo", f'[cli]\ncore = "{__version__}"\n'),
            "subfolder": _folder(folder / "repo" / "src" / "pkg"),
            "extension": _repository(folder / "acme", '[cli]\nextension = "acme"\n'),
            "older pin": _repository(folder / "old", f'[cli]\ncore = "{OLD_CORE}"\n'),
            "umbrella": _folder(folder / "code"),
        }
        _ = _folder(self.places["umbrella"] / "tools" / ".git")
        _install_extension(site)
        self.env = {
            **os.environ,
            "PATH": os.pathsep.join((str(scripts), os.environ["PATH"])),
            "PYTHONPATH": str(site),
            "GRAFTKIT_ORGANISATION": "acme",
            "FAKE_LOG": str(self.log),
            "FAKE_GRAFTKIT": graftkit,
        }

    def run(self, place: str, *args: str) -> subprocess.CompletedProcess[str]:
        """Run the installed graftkit in a place."""
        return subprocess.run(
            [self.graftkit, *args],
            cwd=self.places[place],
            env=self.env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )

    def calls(self, program: str) -> list[list[str]]:
        """Return the arguments of each call a stand-in program received."""
        lines = self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []
        return [call[1:] for call in map(json.loads, lines) if call[0] == program]


def _folder(path: Path) -> Path:
    """Create a folder and return it."""
    path.mkdir(parents=True, exist_ok=True)
    return path


def _repository(path: Path, config: str) -> Path:
    """Create a checkout holding a ``graftkit.toml`` and return it."""
    _ = _folder(path / ".git")
    _ = (path / "graftkit.toml").write_text(config, encoding="utf-8")
    return path


def _install_extension(site: Path) -> None:
    """Make the ``acme`` extension importable from a folder, with its entry point."""
    dist_info = _folder(site / "acme_ext-1.0.dist-info")
    _ = (site / "acme_ext.py").write_text(EXTENSION_MODULE, encoding="utf-8")
    _ = (dist_info / "METADATA").write_text("Metadata-Version: 2.1\nName: acme-ext\nVersion: 1.0\n")
    _ = (dist_info / "entry_points.txt").write_text(
        "[graftkit.extensions]\nacme = acme_ext:EXTENSION\n"
    )


@pytest.fixture
def world(tmp_path: Path, scripts: Path) -> World:
    return World(tmp_path, scripts)


NESTED = "so the clones would nest in it"
SCENARIOS = [
    ("outside", ("--version",), 0, f"graftkit {__version__}"),
    ("outside", ("doctor",), 0, "core commands only"),
    ("outside", ("config", "show"), 0, "organisation"),
    ("outside", ("org", "repos"), 0, "The tools."),
    ("outside", ("org", "clone", "--into", "clones"), 0, "Cloned tools"),
    ("root", ("--version",), 0, f"graftkit {__version__}"),
    ("root", ("doctor",), 0, f"none (core {__version__})"),
    ("root", ("config", "show"), 0, "organisation"),
    ("root", ("org", "repos"), 0, "The tools."),
    ("root", ("org", "clone"), 1, NESTED),
    ("root", ("org", "sync"), 1, NESTED),
    ("subfolder", ("doctor",), 0, f"none (core {__version__})"),
    ("subfolder", ("org", "clone", "--into", "."), 1, NESTED),
    ("extension", ("hello",), 0, "hello from acme"),
    ("extension", ("--version",), 0, f"graftkit {__version__}"),
    ("older pin", ("--version",), 0, f"graftkit {OLD_CORE}"),
    ("older pin", ("org", "repos"), 2, f"pins graftkit {OLD_CORE}, older than"),
    ("umbrella", ("org", "clone", "--into", "."), 0, "Cloned site"),
    ("umbrella", ("org", "sync", "--into", "."), 0, "Not cloned"),
]


@pytest.mark.parametrize(("place", "args", "code", "expected"), SCENARIOS)
def test_each_place_a_command_runs_in(
    world: World, place: str, args: tuple[str, ...], code: int, expected: str
) -> None:
    done = world.run(place, *args)
    assert done.returncode == code, done.stdout + done.stderr
    assert expected in " ".join((done.stdout + done.stderr).split())


@pytest.mark.parametrize(
    ("place", "root"), [("root", "repo"), ("subfolder", "repo"), ("outside", None)]
)
def test_describe_finds_the_root_from_anywhere_in_it(
    world: World, place: str, root: str | None
) -> None:
    found = json.loads(world.run(place, "describe", "--json").stdout)["root"]
    assert (Path(found).name if found else None) == root


def test_an_extension_root_runs_through_uv_in_its_own_environment(world: World) -> None:
    assert world.run("extension", "hello").returncode == 0
    [call] = world.calls("uv")
    assert call[:2] == ["run", "--project"]
    assert Path(call[2]).name == "acme"
    assert call[3:] == ["--frozen", "graftkit", "hello"]


def test_an_older_pin_runs_through_uvx_with_that_version(world: World) -> None:
    assert world.run("older pin", "--version").returncode == 0
    assert world.calls("uvx") == [["--from", f"graftkit=={OLD_CORE}", "graftkit", "--version"]]


def test_a_root_pinned_to_this_version_delegates_nowhere(world: World) -> None:
    assert world.run("root", "describe").returncode == 0
    assert world.calls("uv") == world.calls("uvx") == []


def test_the_umbrella_folder_keeps_the_clones_it_has(world: World) -> None:
    done = world.run("umbrella", "org", "clone", "--into", ".")
    # The folder is shown resolved, so the report says where the clones are.
    assert re.search(r"Already in \S+code: tools", " ".join(done.stderr.split()))
    assert [call[:3] for call in world.calls("gh") if call[:2] == ["repo", "clone"]] == [
        ["repo", "clone", "acme/site"]
    ]

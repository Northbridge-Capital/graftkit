"""The `graftkit` CLI: root-aware developer tooling and agent skill distribution.

This module is the public API for writing extensions, with ``graftkit.testing``.
Everything else is internal and may change in any release. The public API follows semantic
versioning: while the version is ``0.x``, a breaking change bumps the minor version.

A repository adds commands by exposing an ``Extension`` as an entry point in the
``graftkit.extensions`` group and naming it in the ``[cli]`` table of its
``graftkit.toml``; ``graftkit extension new`` scaffolds the standard layout.
"""

from importlib.metadata import version as _version

from cli_interview_kit import (
    CliError,
    Command,
    Consent,
    Console,
    Interview,
    Invocation,
    Option,
    Question,
    non_empty,
    when,
)

from graftkit.extension import Extension
from graftkit.root import Repo

__version__ = _version("graftkit")

__all__ = [
    "CliError",
    "Command",
    "Consent",
    "Console",
    "Extension",
    "Interview",
    "Invocation",
    "Option",
    "Question",
    "Repo",
    "__version__",
    "non_empty",
    "when",
]

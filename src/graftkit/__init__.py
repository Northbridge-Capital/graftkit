"""graftkit's public API: extensions, command declarations, and ``__version__``.

``graftkit.testing`` is public too; ``graftkit._core`` is internal. Semantic versioning applies.
"""

from importlib.metadata import version as _version

from cli_interview_kit import (
    App,
    ChoiceSource,
    CliError,
    Command,
    Consent,
    Console,
    Example,
    Interaction,
    Interview,
    Invocation,
    Option,
    Question,
    non_empty,
    when,
)

from graftkit._core.extension import Extension
from graftkit._core.root import Repo

__version__ = _version("graftkit")

__all__ = [
    "App",
    "ChoiceSource",
    "CliError",
    "Command",
    "Consent",
    "Console",
    "Example",
    "Extension",
    "Interaction",
    "Interview",
    "Invocation",
    "Option",
    "Question",
    "Repo",
    "__version__",
    "non_empty",
    "when",
]

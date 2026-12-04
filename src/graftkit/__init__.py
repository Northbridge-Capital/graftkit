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
    CustomKind,
    Example,
    Interaction,
    Interview,
    Invocation,
    Option,
    Question,
    Validator,
    byte_size,
    non_empty,
    parse_kv,
    when,
    whole_number,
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
    "CustomKind",
    "Example",
    "Extension",
    "Interaction",
    "Interview",
    "Invocation",
    "Option",
    "Question",
    "Repo",
    "Validator",
    "__version__",
    "byte_size",
    "non_empty",
    "parse_kv",
    "when",
    "whole_number",
]

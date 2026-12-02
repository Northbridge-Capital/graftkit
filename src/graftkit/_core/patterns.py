"""The name formats the CLI accepts, defined once for every model and check that uses them."""

_WORDS = r"[a-z0-9]+(-[a-z0-9]+)*"

NAME = f"^{_WORDS}$"
"""Lowercase words joined by single hyphens: skills, extensions, bundles, sources, commands."""

QUALIFIED = f"^({_WORDS}/)?{_WORDS}$"
"""A name, optionally qualified by its vendor: ``skill`` or ``vendor/skill``."""

VERSION = r"^\d+\.\d+\.\d+$"
"""An exact release version of the core, as PyPI has it: ``0.1.0``."""

TAG = r"^[A-Za-z0-9][A-Za-z0-9._-]*$"
"""A release tag."""

# Letters, digits, ``.``, ``-`` and ``_``, but not ``.`` or ``..``, which name folders instead.
_REPOSITORY_PART = r"(?:[\w-][\w.-]*|\.[\w-][\w.-]*|\.\.[\w.-]+)"

REPOSITORY = f"^{_REPOSITORY_PART}/{_REPOSITORY_PART}$"
"""A GitHub repository as ``owner/name``."""

REPOSITORY_NAME = f"^{_REPOSITORY_PART}$"
"""A GitHub repository's name, without its owner."""

ORGANISATION = r"^[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?$"
"""A GitHub organisation's login."""

EMAIL = r"^[^@\s]+@[^@\s]+$"
"""An email address, as git records an author's."""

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

REPOSITORY = r"^[\w.-]+/[\w.-]+$"
"""A GitHub repository as ``owner/name``."""

ORGANISATION = r"^[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?$"
"""A GitHub organisation's login."""

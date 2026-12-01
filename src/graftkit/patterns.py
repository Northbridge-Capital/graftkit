"""The name formats the CLI accepts, defined once for every model and check that uses them."""

NAME = r"^[a-z0-9]+(-[a-z0-9]+)*$"
"""Lowercase words joined by single hyphens: skills, extensions, bundles, sources, commands."""

QUALIFIED = r"^([a-z0-9]+(-[a-z0-9]+)*/)?[a-z0-9]+(-[a-z0-9]+)*$"
"""A name, optionally qualified by its vendor: ``skill`` or ``vendor/skill``."""

TAG = r"^[A-Za-z0-9][A-Za-z0-9._-]*$"
"""A release tag."""

REPOSITORY = r"^[\w.-]+/[\w.-]+$"
"""A GitHub repository as ``owner/name``."""

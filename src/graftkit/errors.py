"""Turning validation errors into one-line messages for the command line."""

from __future__ import annotations

from pydantic import ValidationError


def one_line(error: ValidationError) -> str:
    """Return a validation error as one line: ``field.path: message; ...``."""
    return "; ".join(
        f"{'.'.join(str(part) for part in issue['loc']) or 'file'}: {issue['msg']}"
        for issue in error.errors()
    )

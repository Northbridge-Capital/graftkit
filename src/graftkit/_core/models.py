"""The base of every value object: the config, settings, lock, release files and reports."""

from __future__ import annotations

from typing import Self

from pydantic import BaseModel, ConfigDict


class FrozenModel(BaseModel):
    """An immutable value object that rejects unknown fields, so a misspelled key fails."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    # model_copy(update=...) would skip validation.
    def replaced(self, **changes: object) -> Self:
        """Return a validated copy with some fields changed."""
        current = {name: getattr(self, name) for name in type(self).model_fields}
        return type(self).model_validate({**current, **changes})

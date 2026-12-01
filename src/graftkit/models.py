"""The base of every model read from a file: the config, settings, lock and release files."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


# Immutable, and strict about keys: a typo in a file the user wrote fails with the key's name
# instead of being ignored.
class FileModel(BaseModel):
    """Base for models read from a file: immutable, unknown keys rejected."""

    model_config = ConfigDict(frozen=True, extra="forbid")

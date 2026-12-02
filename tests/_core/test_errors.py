"""Validation errors as one line."""

from __future__ import annotations

import pytest
from pydantic import BaseModel, Field, ValidationError

from graftkit._core.errors import one_line


class _Inner(BaseModel):
    """A nested model."""

    count: int = Field(description="A count.")


class _Outer(BaseModel):
    """A model with a nested field."""

    inner: _Inner = Field(description="The nested model.")


def test_one_line_joins_each_issue_with_its_field_path() -> None:
    with pytest.raises(ValidationError) as error:
        _ = _Outer.model_validate({"inner": {"count": "many"}})
    assert one_line(error.value).startswith("inner.count: Input should be a valid integer")


def test_one_line_names_the_file_for_a_top_level_issue() -> None:
    with pytest.raises(ValidationError) as error:
        _ = _Inner.model_validate("not a table")
    assert one_line(error.value).startswith("file: Input should be")

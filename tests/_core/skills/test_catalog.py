"""A content release, as the CLI reads it."""

from __future__ import annotations

import pytest
from cli_interview_kit import CliError

from graftkit._core.skills.catalog import Catalog, Vendor


def test_a_bundled_vendor_without_a_version_fails_loudly() -> None:
    catalog = Catalog(
        tag="v1",
        commit="c",
        repository="acme/skills",
        shared={},
        bundles={},
        vendors={"acme": Vendor(repository="acme/agent-skills")},
        reviewed={},
    )
    with pytest.raises(CliError, match="pins no version for vendor `acme`"):
        _ = catalog.bundled_version("acme")
    with pytest.raises(CliError, match="not on the allow-list"):
        _ = catalog.vendor("other")

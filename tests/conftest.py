"""Shared pytest fixtures."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date

import pytest

from finsight.config import get_settings
from finsight.models import Evidence, SourceType, make_evidence_id


@pytest.fixture(autouse=True)
def _isolated_env(monkeypatch: pytest.MonkeyPatch, tmp_path: object) -> Iterator[None]:
    """Keep tests independent of the developer's real environment and .env file."""
    import os

    for key in list(os.environ):
        if key.startswith("FINSIGHT_") or key == "ANTHROPIC_API_KEY":
            monkeypatch.delenv(key, raising=False)
    monkeypatch.chdir(tmp_path)  # so no stray .env is picked up
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def sample_evidence() -> Evidence:
    return Evidence(
        evidence_id=make_evidence_id(SourceType.SEC_FILING, "test|10-K|2025"),
        source_type=SourceType.SEC_FILING,
        ticker="TEST",
        title="Annual report FY2025",
        source_url="https://www.sec.gov/Archives/edgar/data/1/000000000025000001/test-10k.htm",
        publisher="SEC EDGAR",
        form_type="10-K",
        filing_date=date(2026, 2, 20),
        period_start=date(2025, 1, 1),
        period_end=date(2025, 12, 31),
        fiscal_period="FY2025",
    )

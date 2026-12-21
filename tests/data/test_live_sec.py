"""Real calls to SEC EDGAR. Skipped by default; run with:  uv run pytest -m network

Set LIVE_TEST_SEC_USER_AGENT="YourApp your-email@example.com" first.
"""

import os
from pathlib import Path

import pytest

from finsight.config import Settings
from finsight.data import build_data_sources

pytestmark = pytest.mark.network


@pytest.fixture
def live_settings(tmp_path: Path) -> Settings:
    agent = os.environ.get("LIVE_TEST_SEC_USER_AGENT")
    if not agent:
        pytest.skip("set LIVE_TEST_SEC_USER_AGENT to run live SEC tests")
    return Settings(demo_mode=False, sec_user_agent=agent, cache_dir=tmp_path)


def test_live_apple(live_settings: Settings) -> None:
    sources = build_data_sources(live_settings)
    company = sources.sec.lookup_company("AAPL")
    assert company.cik == "0000320193"
    assert sources.sec.recent_filings(company, forms=("10-K",), limit=1)
    facts = sources.sec.financial_facts(company).facts
    assert any(f.concept == "Revenues" and f.fiscal_period == "FY" for f in facts)
    assert sources.commentary.management_commentary(company).available

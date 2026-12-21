from datetime import date
from pathlib import Path

import pytest

from finsight.config import Settings
from finsight.data import DataUnavailableError, build_data_sources
from finsight.data.demo_sources import DemoCommentarySource, DemoMarketSource, DemoSecSource
from finsight.data.market import StooqClient
from finsight.data.sec import SecEdgarClient
from finsight.models import SourceType


def test_demo_sec_source() -> None:
    sec = DemoSecSource()
    company = sec.lookup_company("demo")
    assert company.is_demo and company.ticker == "DEMO"
    filings = sec.recent_filings(company, limit=3)
    assert [f.filing_date for f in filings] == sorted(
        (f.filing_date for f in filings), reverse=True
    )
    bundle = sec.financial_facts(company)
    ids = {e.evidence_id for e in bundle.evidence}
    assert bundle.facts and all(f.evidence_id in ids for f in bundle.facts)


def test_demo_rejects_real_tickers() -> None:
    with pytest.raises(DataUnavailableError, match="fictional"):
        DemoSecSource().lookup_company("AAPL")


def test_demo_market_filters_range() -> None:
    bundle = DemoMarketSource().daily_prices("DEMO", date(2026, 6, 1), date(2026, 6, 30))
    assert all(date(2026, 6, 1) <= p.day <= date(2026, 6, 30) for p in bundle.series.points)
    assert bundle.evidence.source_type is SourceType.MARKET_DATA
    with pytest.raises(DataUnavailableError):
        DemoMarketSource().daily_prices("DEMO", date(2000, 1, 1), date(2000, 2, 1))


def test_demo_commentary_and_simulated_outage() -> None:
    company = DemoSecSource().lookup_company("DEMO")
    result = DemoCommentarySource().management_commentary(company)
    assert result.available and {e.source_type for e in result.evidence} == {
        SourceType.EARNINGS_TRANSCRIPT,
        SourceType.EARNINGS_RELEASE,
    }
    outage = DemoCommentarySource(available=False).management_commentary(company)
    assert not outage.available and outage.reason


def test_factory_demo_and_live(tmp_path: Path) -> None:
    assert build_data_sources(Settings()).is_demo
    live = build_data_sources(
        Settings(
            demo_mode=False,
            sec_user_agent="FinSightTest test@example.com",
            cache_dir=tmp_path / "cache",
        )
    )
    assert not live.is_demo
    assert isinstance(live.sec, SecEdgarClient) and isinstance(live.market, StooqClient)
    assert (tmp_path / "cache" / "http_cache.sqlite3").exists()

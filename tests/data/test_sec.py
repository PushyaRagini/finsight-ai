import json
from datetime import date

import httpx
import pytest

from finsight.data.errors import DataUnavailableError
from finsight.data.http import HttpClient
from finsight.data.sec import SecEdgarClient, filing_index_url, pad_cik
from finsight.models import SourceType
from tests.data import fakes


def sec_handler(request: httpx.Request) -> httpx.Response:
    url = str(request.url)
    if url.endswith("company_tickers.json"):
        return httpx.Response(200, json=fakes.TICKERS)
    if "/submissions/" in url:
        return httpx.Response(200, json=fakes.SUBMISSIONS)
    if "/companyfacts/" in url:
        return httpx.Response(200, json=fakes.COMPANYFACTS)
    return httpx.Response(404)


@pytest.fixture
def client() -> SecEdgarClient:
    http = HttpClient(source="sec", transport=httpx.MockTransport(sec_handler))
    return SecEdgarClient(http)


def test_lookup_company(client: SecEdgarClient) -> None:
    company = client.lookup_company(" fake ")
    assert company.ticker == "FAKE" and company.cik == "0001234567"
    assert company.name == "FAKE CORP" and company.exchanges == ["Nasdaq"]
    assert client.lookup_company("brk.b").ticker == "BRK-B"


def test_unknown_ticker_is_unavailable(client: SecEdgarClient) -> None:
    with pytest.raises(DataUnavailableError, match="NOPE"):
        client.lookup_company("NOPE")


def test_recent_filings_filters_forms_and_builds_urls(client: SecEdgarClient) -> None:
    company = client.lookup_company("FAKE")
    filings = client.recent_filings(company)
    assert [f.form_type for f in filings] == ["8-K", "10-Q", "8-K", "10-K"]  # Form 4 dropped
    first = filings[0]
    assert first.source_url == (
        "https://www.sec.gov/Archives/edgar/data/1234567/000123456726000004/fake-8k.htm"
    )
    assert first.filing_date == date(2026, 11, 2) and "2.02" in (first.excerpt or "")
    assert first.source_type is SourceType.SEC_FILING and not first.is_demo
    assert len(client.recent_filings(company, forms=("10-K",))) == 1
    assert len(client.recent_filings(company, limit=2)) == 2
    with pytest.raises(DataUnavailableError):
        client.recent_filings(company, forms=("S-1",))


def test_financial_facts_selection_rules(client: SecEdgarClient) -> None:
    company = client.lookup_company("FAKE")
    bundle = client.financial_facts(company)
    by = {(f.concept, f.fiscal_period, f.period_end.isoformat()): f for f in bundle.facts}

    # priority tag wins for FY2025; older tag still fills FY2024
    assert by[("Revenues", "FY", "2025-12-31")].value == 1000.0
    assert by[("Revenues", "FY", "2024-12-31")].value == 900.0
    # quarterly values kept, nine-month cumulative value ignored
    quarters = sorted(
        f.value for f in bundle.facts if f.concept == "Revenues" and f.fiscal_period == "Q3"
    )
    assert quarters == [250.0, 270.0]
    # restated value (filed later) wins
    assert by[("NetIncomeLoss", "FY", "2024-12-31")].value == 85.0
    # balance sheet: year-end only as FY, latest quarter as Q3
    assert ("Assets", "Q3", "2025-12-31") not in by
    assert by[("Assets", "Q3", "2026-09-30")].period_start is None
    assert by[("EarningsPerShareDiluted", "FY", "2025-12-31")].unit == "USD/shares"


def test_every_fact_cites_an_xbrl_evidence_item(client: SecEdgarClient) -> None:
    bundle = client.financial_facts(client.lookup_company("FAKE"))
    ids = {e.evidence_id for e in bundle.evidence}
    assert all(f.evidence_id in ids for f in bundle.facts)
    k10 = next(e for e in bundle.evidence if e.accession_number == fakes.K25)
    assert k10.source_type is SourceType.XBRL_FACT
    assert k10.source_url == filing_index_url(fakes.CIK, fakes.K25)
    assert k10.fiscal_period == "FY2025"


def test_missing_facts_are_unavailable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if "/companyfacts/" in str(request.url):
            return httpx.Response(200, content=json.dumps({"facts": {}}).encode())
        return sec_handler(request)

    client = SecEdgarClient(HttpClient(source="sec", transport=httpx.MockTransport(handler)))
    with pytest.raises(DataUnavailableError):
        client.financial_facts(client.lookup_company("FAKE"))


def test_pad_cik() -> None:
    assert pad_cik(320193) == "0000320193" == pad_cik("320193")

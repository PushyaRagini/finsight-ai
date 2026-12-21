from datetime import date

import httpx
import pytest

from finsight.data.errors import DataUnavailableError, UpstreamError
from finsight.data.http import HttpClient
from finsight.data.market import StooqClient, parse_stooq_csv, stooq_symbol

CSV = """Date,Open,High,Low,Close,Volume
2026-12-17,100,102,99,101,1000
2026-12-16,98,100.5,97.5,100,1500
"""


def test_symbol_mapping() -> None:
    assert stooq_symbol("AAPL") == "aapl.us"
    assert stooq_symbol("BRK.B") == "brk-b.us"


def test_parse_csv_sorts_by_day() -> None:
    points = parse_stooq_csv(CSV)
    assert [p.day for p in points] == [date(2026, 12, 16), date(2026, 12, 17)]
    assert points[-1].close == 101 and points[0].volume == 1500


@pytest.mark.parametrize("body", ["", "No data", "<!DOCTYPE html><html>verify</html>"])
def test_non_csv_replies_are_unavailable(body: str) -> None:
    with pytest.raises(DataUnavailableError):
        parse_stooq_csv(body)


def test_bad_csv_is_upstream_error() -> None:
    with pytest.raises(UpstreamError):
        parse_stooq_csv("a,b,c\n1,2,3\n")
    with pytest.raises(UpstreamError):
        parse_stooq_csv("Date,Open,High,Low,Close,Volume\n2026-01-01,x,1,1,1,1\n")


def test_client_requires_key() -> None:
    client = StooqClient(HttpClient(source="stooq"), api_key=None)
    with pytest.raises(DataUnavailableError, match="FINSIGHT_STOOQ_API_KEY"):
        client.daily_prices("AAPL", date(2026, 1, 1), date(2026, 12, 1))


def test_client_sends_key_but_never_cites_it() -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(request.url.params)
        return httpx.Response(200, text=CSV)

    http = HttpClient(source="stooq", transport=httpx.MockTransport(handler))
    bundle = StooqClient(http, api_key="KEY123").daily_prices(
        "aapl", date(2026, 12, 1), date(2026, 12, 18)
    )
    assert seen["apikey"] == "KEY123" and seen["s"] == "aapl.us" and seen["d1"] == "20261201"
    assert "KEY123" not in bundle.evidence.model_dump_json()
    assert bundle.series.evidence_id == bundle.evidence.evidence_id
    assert bundle.evidence.period_end == date(2026, 12, 17)
    assert bundle.series.ticker == "AAPL"

from datetime import date

from mcp import Client

from finsight.data.base import CommentaryResult
from finsight.data.demo_sources import DemoCommentarySource, DemoMarketSource, DemoSecSource
from finsight.data.errors import UpstreamError
from finsight.mcp_servers import create_commentary_server, create_market_server, create_sec_server
from finsight.models import Company


async def test_sec_server_lists_read_only_tools() -> None:
    async with Client(create_sec_server(DemoSecSource())) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
    assert set(tools) == {"lookup_company", "list_recent_filings", "get_financial_facts"}
    assert all(t.annotations and t.annotations.read_only_hint for t in tools.values())
    assert all(t.output_schema for t in tools.values())


async def test_sec_server_happy_path_and_errors() -> None:
    async with Client(create_sec_server(DemoSecSource())) as client:
        ok = (await client.call_tool("lookup_company", {"ticker": "demo"})).structured_content
        assert ok and ok["ok"] and ok["company"]["ticker"] == "DEMO"

        missing = (await client.call_tool("lookup_company", {"ticker": "AAPL"})).structured_content
        assert missing and not missing["ok"] and missing["error"]["code"] == "unavailable"

        bad = await client.call_tool("lookup_company", {"ticker": "not a ticker!"})
        assert bad.structured_content and bad.structured_content["error"]["code"] == "invalid_input"

        forms = await client.call_tool("list_recent_filings", {"ticker": "DEMO", "forms": ["S-1"]})
        assert forms.structured_content and forms.structured_content["error"]["code"] == (
            "invalid_input"
        )
        limit = await client.call_tool("list_recent_filings", {"ticker": "DEMO", "limit": 99})
        assert limit.structured_content and not limit.structured_content["ok"]


async def test_market_server_validates_range() -> None:
    async with Client(create_market_server(DemoMarketSource())) as client:
        ok = await client.call_tool(
            "get_daily_prices", {"ticker": "DEMO", "start": "2026-06-01", "end": "2026-06-30"}
        )
        assert ok.structured_content and ok.structured_content["ok"]
        backwards = await client.call_tool(
            "get_daily_prices", {"ticker": "DEMO", "start": "2026-06-30", "end": "2026-06-01"}
        )
        assert backwards.structured_content and backwards.structured_content["error"]["code"] == (
            "invalid_input"
        )
        too_long = await client.call_tool(
            "get_daily_prices", {"ticker": "DEMO", "start": "2000-01-01", "end": "2026-01-01"}
        )
        assert too_long.structured_content and not too_long.structured_content["ok"]


class _FailingMarket:
    def daily_prices(self, ticker: str, start: date, end: date):  # type: ignore[no-untyped-def]
        raise UpstreamError("stooq", "gave up after retries: HTTP 503")


async def test_upstream_failure_becomes_error_envelope() -> None:
    async with Client(create_market_server(_FailingMarket())) as client:  # type: ignore[arg-type]
        r = await client.call_tool(
            "get_daily_prices", {"ticker": "DEMO", "start": "2026-06-01", "end": "2026-06-30"}
        )
    assert not r.is_error and r.structured_content
    assert r.structured_content["error"] == {
        "code": "upstream",
        "message": "gave up after retries: HTTP 503",
    }


async def test_commentary_server_reports_unavailable_reason() -> None:
    server = create_commentary_server(DemoSecSource(), DemoCommentarySource(available=False))
    async with Client(server) as client:
        r = await client.call_tool("get_management_commentary", {"ticker": "DEMO"})
    data = r.structured_content
    assert data and data["ok"] and not data["available"]
    assert "unavailable" in data["unavailable_reason"]


class _NoCommentary:
    def management_commentary(self, company: Company) -> CommentaryResult:
        return CommentaryResult(available=False, reason="none")


async def test_commentary_server_with_custom_source() -> None:
    server = create_commentary_server(DemoSecSource(), _NoCommentary())
    async with Client(server) as client:
        r = await client.call_tool("get_management_commentary", {"ticker": "DEMO"})
    assert r.structured_content and r.structured_content["unavailable_reason"] == "none"

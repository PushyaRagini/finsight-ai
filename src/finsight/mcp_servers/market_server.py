"""MCP server exposing historical market prices as a tool."""

from __future__ import annotations

from datetime import date, timedelta

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import BaseModel

from finsight.data.base import MarketDataSource
from finsight.mcp_servers.common import InvalidInputError, ToolError, normalise_ticker, run_tool
from finsight.models import Evidence, PriceSeries

MAX_RANGE = timedelta(days=366 * 10)


class PricesResponse(BaseModel):
    ok: bool
    series: PriceSeries | None = None
    evidence: Evidence | None = None
    error: ToolError | None = None


def create_market_server(source: MarketDataSource) -> MCPServer:
    server = MCPServer(
        "finsight-market",
        instructions="Read-only historical daily prices for US-listed stocks.",
    )

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=True))
    def get_daily_prices(ticker: str, start: date, end: date) -> PricesResponse:
        """Daily open/high/low/close/volume between start and end (YYYY-MM-DD, inclusive)."""

        def build() -> PricesResponse:
            if start > end:
                raise InvalidInputError("start must be on or before end")
            if end - start > MAX_RANGE:
                raise InvalidInputError("date range may not exceed 10 years")
            bundle = source.daily_prices(normalise_ticker(ticker), start, end)
            return PricesResponse(ok=True, series=bundle.series, evidence=bundle.evidence)

        return run_tool("get_daily_prices", build, lambda err: PricesResponse(ok=False, error=err))

    return server

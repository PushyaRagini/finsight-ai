"""FinSight's MCP servers (SEC EDGAR, market data, management commentary)."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from finsight.data import DataSources
from finsight.mcp_servers.commentary_server import create_commentary_server
from finsight.mcp_servers.market_server import create_market_server
from finsight.mcp_servers.sec_server import create_sec_server

SERVER_NAMES = ("sec", "market", "commentary")


def create_servers(sources: DataSources) -> dict[str, MCPServer]:
    return {
        "sec": create_sec_server(sources.sec),
        "market": create_market_server(sources.market),
        "commentary": create_commentary_server(sources.sec, sources.commentary),
    }


__all__ = [
    "SERVER_NAMES",
    "create_commentary_server",
    "create_market_server",
    "create_sec_server",
    "create_servers",
]

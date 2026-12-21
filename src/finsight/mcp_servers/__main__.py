"""Run one FinSight MCP server over stdio.

    uv run python -m finsight.mcp_servers sec
    uv run python -m finsight.mcp_servers market
    uv run python -m finsight.mcp_servers commentary

Any MCP client (Claude Desktop, MCP Inspector, or FinSight's own agents) can launch these.
Logs go to stderr, because stdout carries the MCP protocol.
"""

from __future__ import annotations

import argparse
import sys

from finsight.config import get_settings
from finsight.data import build_data_sources
from finsight.logging_config import configure_logging
from finsight.mcp_servers import SERVER_NAMES, create_servers


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m finsight.mcp_servers")
    parser.add_argument("server", choices=SERVER_NAMES)
    args = parser.parse_args(argv)
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)  # StreamHandler -> stderr
    server = create_servers(build_data_sources(settings))[args.server]
    server.run("stdio")
    return 0


if __name__ == "__main__":
    sys.exit(main())

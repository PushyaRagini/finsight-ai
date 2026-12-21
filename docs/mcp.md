# FinSight MCP servers

FinSight exposes its data sources as three [Model Context Protocol](https://modelcontextprotocol.io)
servers, built with the official Python SDK (`mcp` 2.x, `MCPServer`).

| Server | Tools |
|---|---|
| `sec` | `lookup_company(ticker)`, `list_recent_filings(ticker, forms, limit)`, `get_financial_facts(ticker)` |
| `market` | `get_daily_prices(ticker, start, end)` |
| `commentary` | `get_management_commentary(ticker)` |

All tools are read-only and return structured JSON with an `ok` flag. Failures come back as
`error.code` = `unavailable`, `upstream` or `invalid_input` instead of crashing.

## Run a server yourself

```bash
uv run python -m finsight.mcp_servers sec        # speaks MCP over stdin/stdout
uv run finsight mcp-check DEMO                   # launches all three and calls every tool
```

## Use them from Claude Desktop (optional)

Add this to Claude Desktop's `claude_desktop_config.json` (replace the path):

```json
{
  "mcpServers": {
    "finsight-sec": {
      "command": "uv",
      "args": ["--directory", "/Users/you/finsight-ai", "run", "python", "-m", "finsight.mcp_servers", "sec"],
      "env": {"FINSIGHT_DEMO_MODE": "true"}
    }
  }
}
```

For live SEC data set `"FINSIGHT_DEMO_MODE": "false"` and
`"FINSIGHT_SEC_USER_AGENT": "FinSightAI you@example.com"`.

## How the client protects the agents

`finsight.mcp_client.ResearchToolClient` does not trust server output: it re-validates
every result against the Pydantic schemas, rejects evidence for the wrong ticker or facts
that cite missing evidence, sanitises excerpts and tags prompt-injection patterns in
`Evidence.injection_flags`. Stdio servers receive only `FINSIGHT_*` and proxy variables,
never LLM API keys.

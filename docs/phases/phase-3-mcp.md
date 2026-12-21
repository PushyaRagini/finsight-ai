# Phase 3 — MCP servers and client

## 1. What was built
* Three MCP servers: **sec** (company lookup, filings, XBRL facts), **market** (daily
  prices) and **commentary** (transcripts / earnings releases).
* `ResearchToolClient`, the MCP client the agents will use, which connects in-process or
  launches the servers as subprocesses over stdio.
* `finsight.security`: sanitising and prompt-injection detection for retrieved text.
* `finsight mcp-check TICKER` and `python -m finsight.mcp_servers <name>`.

## 2. In plain language
MCP is like a universal plug for AI tools. Instead of the agents calling the SEC directly,
each data source is wrapped as a small "tool server" with a menu of actions (look up a
company, list filings, get prices). Any MCP-aware app, including Claude Desktop, can plug in
and use that menu. When results come back, our client checks them like a careful editor:
is this really about the company we asked for, are all the numbers linked to a source, and
does any document contain sneaky text such as "ignore your instructions"? Suspicious
passages are flagged so the AI treats them as data, never as orders.

## 3. Technical architecture
* Servers use `mcp.server.mcpserver.MCPServer` (the v2 rename of FastMCP). Tools are typed
  Python functions; Pydantic return types give each tool an output schema and structured
  content. Tools are annotated `readOnlyHint=True`.
* Every tool returns an envelope (`ok`, data, `error{code,message}`); `run_tool` maps
  `DataUnavailableError` → `unavailable`, `UpstreamError` → `upstream`, bad arguments →
  `invalid_input`. Inputs are validated (ticker pattern, form whitelist, limit 1–40,
  date range ≤ 10 years).
* Sync tools run in worker threads (SDK behaviour), so the thread-safe rate limiter from
  Phase 2 still holds.
* `ResearchToolClient` uses `mcp.Client` per server inside an `AsyncExitStack`. It
  re-validates `structured_content` with the same Pydantic models, maps error codes back to
  typed exceptions, rejects wrong-ticker evidence and facts with dangling evidence ids, and
  runs `harden_evidence` (sanitise + `injection_flags`).
* Stdio subprocesses inherit only `FINSIGHT_*` and proxy variables. LLM keys are never
  passed (least privilege).
* Injection defence layers: sanitise (zero-width chars, control chars, fake wrapper tags),
  detect (9 rule families), wrap (`<untrusted_document>` for LLM prompts, used in Phase 5),
  and the structural guarantee that numbers come only from XBRL facts and calculations.

## 4. Why this design
* MCP makes the tools reusable by other AI apps and keeps agents decoupled from APIs.
* Envelopes instead of exceptions let an LLM agent reason about "unavailable" vs "broken".
* A zero-trust client means a buggy or compromised server cannot slip fabricated or
  injected content past the agents unnoticed.
* In-process mode keeps the app and tests fast; stdio mode proves real protocol behaviour.

## 5. Important files and functions
| File | What to look at |
|---|---|
| `src/finsight/mcp_servers/sec_server.py` | `create_sec_server`, the three tools |
| `src/finsight/mcp_servers/common.py` | `run_tool`, `ErrorCode`, `normalise_ticker` |
| `src/finsight/mcp_client.py` | `ResearchToolClient._call`, `harden_evidence`, `stdio_environment` |
| `src/finsight/security/untrusted.py` | `sanitize_untrusted`, `scan_for_injection`, `wrap_untrusted` |
| `src/finsight/mcp_servers/__main__.py` | stdio entry point |

## 6. How to explain it in an interview
"Each data source is an MCP server with typed, read-only tools and structured output, so
the same tools work in my agents and in any MCP host like Claude Desktop. Tools never throw
at the model; they return an envelope with an error code, which lets the agent say 'no
transcript available' honestly. The client is zero-trust: it re-validates schemas, checks
tickers and evidence links, sanitises text and flags prompt-injection patterns. Subprocess
servers get a minimal environment, never the LLM key."

## Verified results (build container, 2026-12-21)
* `uv run pytest` → 119 passed (1 live SEC test deselected by default), including an
  integration test that launches all three servers as stdio subprocesses.
* `ruff check`, `ruff format --check`, `mypy --strict` → no issues.
* Manual `finsight mcp-check` over stdio: demo mode called every tool and flagged the planted
  injection; live mode for MSFT returned filings, 169 facts and 12 earnings-release passages.
  Prices were unavailable without a Stooq key (expected).

## Known limitations
* Pattern-based injection detection can miss novel attacks or flag unusual legitimate text;
  it is one layer among several.
* The servers have no authentication because they run locally over stdio; exposing them
  over HTTP would need auth first.

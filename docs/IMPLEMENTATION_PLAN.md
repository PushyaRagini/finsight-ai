# FinSight AI — Implementation plan

Dependency versions were checked on PyPI on 2026-12-21. Each phase ends with passing
tests, a written phase report in `docs/phases/`, and a commit.

| Phase | Goal | Main pieces | Status |
|---|---|---|---|
| 1 | **Foundation** | Project layout (uv, Python 3.12), settings + secret handling, redacting logger, Pydantic domain models (evidence, facts, metrics, claims, memo, critic report), evidence store with citation checks, synthetic demo fixture, CLI, unit tests, CI | ✅ Done |
| 2 | **Data clients** | SEC EDGAR client (submissions, filings, XBRL companyfacts), market prices client (Stooq, free key), management commentary (your own transcripts → SEC 8-K earnings release → "unavailable"); shared HTTP layer with rate limiting, retries (tenacity), SQLite cache, logging; demo-mode sources | ✅ Done |
| 3 | **MCP servers + client** | Three MCP servers (`sec`, `market`, `commentary`) built with the official `mcp` SDK v2 (`MCPServer`); `ResearchToolClient` (in-process or stdio) that re-validates results; prompt-injection sanitising and flagging; contract tests | ✅ Done |
| 4 | **Financial analysis** | Deterministic growth, margin, return, cash-flow, leverage, volatility, drawdown and P/E metrics, each a `CalculatedMetric` with formula + input evidence; rule-based risk flags | ✅ Done |
| 5 | **Agents + LangGraph** | Supervisor, SEC, Earnings, Market, Analysis, Memo Writer, Critic; shared state; parallel fan-out of research agents; conditional routing; bounded revision loop; LLM provider layer (Anthropic, OpenAI-compatible, offline demo); prompt-injection defences | ✅ Done |
| 6 | **Streamlit dashboard** | Ticker search, live agent status, metrics + charts, bull/bear findings, citations, critic results, memo download | ✅ Done |
| 7 | **Evaluation + shipping** | Citation-accuracy and unsupported-claim evals, integration tests, Dockerfile, finished README with Mermaid diagram, PostgreSQL option | ✅ Done |

## Guiding rules

* **No fabricated numbers or citations.** Numbers come only from retrieved facts or
  deterministic calculations; every claim cites evidence ids that must exist.
* **Facts vs. calculations vs. interpretations** are separate, labelled claim types.
* **Retrieved text is untrusted.** It is never treated as instructions: Phase 3 sanitises
  and flags it, Phase 5 wraps it in `<untrusted_document>` tags, tells every model so,
  drops flagged passages and has the Critic reject claims that rely on them.
* **Demo mode first.** Everything runs on clearly labelled synthetic data without keys.
* **No trading, no personalised advice.** Every memo carries a disclaimer.

## Current dependency choices

| Package | Version | Why |
|---|---|---|
| pydantic | 2.14 | Structured, validated data and LLM outputs |
| pydantic-settings | 2.16 | Typed settings from env vars / `.env` |
| httpx | 0.29 | HTTP client (sync + async) for data sources |
| tenacity | 9.2 | Retries with exponential backoff |
| pytest / pytest-asyncio | 9.2 / 1.5 | Tests |
| ruff / mypy | 0.17 / 2.5 | Lint, format, strict type-checking |
| mcp | 2.4 | Official MCP SDK: servers (`MCPServer`) and `Client` |
| langgraph | 1.3.5 | Agent graph: shared state, parallel fan-out, conditional routing |
| anthropic | 2.23 | Official Claude SDK (structured output, adaptive thinking, fallbacks) |

| streamlit | 1.68 | Dashboard |
| pandas / plotly | 3.1 / 7.2 | Dashboard tables and charts |

| sqlalchemy | 2.1 | Run history (SQLite default) |
| psycopg (optional `postgres` extra) | 3.3 | PostgreSQL driver |

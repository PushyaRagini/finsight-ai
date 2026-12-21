# FinSight AI — Multi-Agent Financial Research Analyst

FinSight AI researches publicly traded US companies and writes **evidence-grounded
research memos**. Specialised AI agents gather SEC filings, earnings commentary and market
data, deterministic Python code computes the numbers, a writer agent drafts the memo, and a
critic agent checks every claim against the retrieved evidence before it is shown.

> **Status: Phases 1–6 of 7 are complete** (foundation, data clients, MCP servers,
> financial analysis, agents, dashboard). Evals and Docker come next. See
> [the implementation plan](docs/IMPLEMENTATION_PLAN.md).

> ⚠️ Educational project. Not investment advice. No trading or personalised recommendations.

## Architecture

```mermaid
flowchart LR
    UI[CLI / Streamlit dashboard] --> SUP[Supervisor agent]
    SUP -->|parallel| SEC[SEC research agent]
    SUP -->|parallel| ERN[Earnings agent]
    SUP -->|parallel| MKT[Market research agent]
    SEC <-->|MCP| SECS[(SEC EDGAR MCP server)]
    ERN <-->|MCP| TRS[(Transcripts MCP server)]
    MKT <-->|MCP| MKS[(Market data MCP server)]
    SEC & ERN & MKT --> ES[(Evidence store)]
    ES --> FIN[Financial analysis agent<br/>deterministic Python]
    FIN --> WR[Memo writer agent]
    WR --> CR{Critic agent}
    CR -->|unsupported claims,<br/>bounded retries| WR
    CR -->|approved or retries used up| FINAL[Finalize: drop unverified claims]
    FINAL --> OUT[Memo + citations]
    OUT --> UI
```


## What exists today (Phase 1)

* Typed settings from environment variables, with demo mode on by default and secrets kept
  out of logs and printouts.
* A logger that masks anything that looks like an API key.
* Pydantic models for evidence, reported facts, price history, calculated metrics, memo
  claims (fact / calculation / interpretation) and critic verdicts.
* An evidence store that detects fabricated citations and metrics.
* A **synthetic** demo fixture for a fictional company, *Demo Analytics Corp.* (`DEMO`).
* A small CLI, unit tests, lint + strict type checks, and a GitHub Actions workflow.

## What exists today (Phase 2)

* A shared HTTP layer with per-source rate limits, retries with backoff (honouring
  `Retry-After`), a SQLite response cache and secret-safe request logging.
* **SEC EDGAR client**: ticker → company, recent 10-K/10-Q/8-K filings, and normalised XBRL
  facts (revenue, margins, cash flow, balance sheet, EPS) with restatement handling.
* **Market data** from Stooq (needs a free key) with clear "unavailable" handling.
* **Management commentary** from your own transcripts or the company's SEC-filed earnings
  press release, never scraped transcripts.
* Demo-mode versions of every source, and `finsight fetch TICKER` to try them.

## What exists today (Phase 3)

* Three **MCP servers** (`sec`, `market`, `commentary`) built with the official MCP SDK,
  runnable over stdio by any MCP host ([details](docs/mcp.md)).
* An MCP client for the agents that re-validates every result and does not trust servers.
* **Prompt-injection defences**: retrieved text is sanitised and instruction-like content is
  flagged (the demo data contains a planted attack that is caught).
* `finsight mcp-check TICKER` launches the servers and calls every tool.

## What exists today (Phase 4)

* **Deterministic financial analysis**: growth, margins, returns, free cash flow, leverage,
  volatility, drawdown and P/E, each with its formula and source evidence
  ([catalogue](docs/metrics.md)). Missing inputs give "n/a" with a reason, never a guess.
* Rule-based **risk flags** (net loss, revenue decline, high leverage, margin compression…).
* `finsight analyze TICKER` prints the full analysis.

## What exists today (Phase 5)

* Seven agents wired into a **LangGraph** workflow: the three research agents run in
  parallel, routing is conditional, and the writer/critic revision loop is bounded
  ([details](docs/agents.md)).
* A model layer: **Claude** via the official Anthropic SDK (structured output, adaptive
  thinking, server-side fallbacks), an optional OpenAI-compatible endpoint, and an offline
  demo provider that needs no key.
* The **Critic** checks every claim in code (citations exist, every number matches a source)
  and asks a model whether text passages really support factual claims. Claims that still
  fail after the last revision are removed and the memo says so.
* `finsight research TICKER --out memo.md` writes a Markdown memo with labelled claims,
  calculations, bull/bear points, data gaps and numbered sources.

## What exists today (Phase 6)

* A **Streamlit dashboard** (`uv run finsight ui`): ticker search, live agent progress,
  headline metrics, price/revenue/margin charts, every metric with its formula and
  sources, bull vs bear findings, numbered citations with links, Critic results, and memo
  download (Markdown or JSON) ([details](docs/phases/phase-6-dashboard.md)).

## Quick start (Mac + VS Code)

```bash
# 1. Install uv (Python package manager) once
curl -LsSf https://astral.sh/uv/install.sh | sh

# 2. Get the code and install dependencies (uv downloads Python 3.12 if needed)
git clone https://github.com/PushyaRagini/finsight-ai.git
cd finsight-ai
uv sync

# 3. Optional: create your local settings file
cp .env.example .env

# 4. Try it
uv run finsight info         # shows configuration (never prints secret values)
uv run finsight demo-check   # loads the synthetic demo data
uv run finsight fetch DEMO   # runs every data source on the demo company
uv run finsight mcp-check DEMO   # same, through the MCP servers
uv run finsight analyze DEMO     # financial metrics and risk flags
uv run finsight research DEMO --out demo_memo.md   # the full multi-agent workflow
uv run finsight ui           # opens the dashboard at http://localhost:8501
uv run pytest                # runs the tests
```

### Live data (optional, free)

In `.env` set `FINSIGHT_DEMO_MODE=false` and `FINSIGHT_SEC_USER_AGENT="FinSightAI you@example.com"`
(the SEC requires a contact email). Optionally add a free `FINSIGHT_STOOQ_API_KEY` for prices.

```bash
uv run finsight fetch AAPL
```

To have Claude write the memo, also set `FINSIGHT_LLM_PROVIDER=anthropic` and your
`ANTHROPIC_API_KEY` (from the Claude Console; API usage is billed by Anthropic). Then:

```bash
uv run finsight research AAPL --out aapl_memo.md
```

Open the folder in VS Code and accept the recommended extensions (Python, Ruff, Mypy).
Pick `.venv/bin/python` as the interpreter if prompted.

## Project layout

```
src/finsight/
  config.py            settings from env vars (SecretStr for keys)
  logging_config.py    logging with secret redaction
  evidence_store.py    evidence registry + citation checks
  data/                HTTP layer, SEC / Stooq / commentary clients, demo sources
  mcp_servers/         MCP servers exposing the data sources as tools
  mcp_client.py        MCP client used by the agents
  security/            prompt-injection sanitising and detection
  analysis/            deterministic metrics and risk flags
  llm/                 Claude, OpenAI-compatible and offline demo model providers
  agents/              the seven agents, Critic checks, prompts and the LangGraph graph
  report.py            renders a memo as Markdown
  ui/                  Streamlit dashboard (app.py) and its table/chart helpers (view.py)
  models/              Pydantic domain models
  demo/                demo-mode loader + synthetic fixture
  cli.py               `finsight` command
scripts/make_demo_fixture.py   regenerates the synthetic fixture
tests/unit/, tests/data/   unit tests (tests/data/test_live_sec.py hits the real SEC; opt-in)
docs/                  plan and per-phase reports
```

## Data sources

Free sources only: SEC EDGAR (filings and XBRL, requires a contact email in the User-Agent),
Stooq (historical prices, free key), and management commentary from transcripts you are
allowed to use or the SEC-filed earnings press release ([details](docs/transcripts.md)).
When a source is unavailable the memo says so instead of guessing.

## Demo data notice

Everything under `src/finsight/demo/fixtures/` is **synthetic**. Demo Analytics Corp. is a
fictional company; its filings, numbers, quotes and prices are invented and every item is
labelled `is_demo=true` with a `demo://` URL.

## License

MIT

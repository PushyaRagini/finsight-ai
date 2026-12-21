# FinSight AI — Multi-Agent Financial Research Analyst

FinSight AI researches publicly traded US companies and writes **evidence-grounded
research memos**. Specialised AI agents gather SEC filings, earnings commentary and market
data, deterministic Python code computes the numbers, a writer agent drafts the memo, and a
critic agent checks every claim against the retrieved evidence before it is shown.

> **Status: Phase 1 of 7 (foundation) is complete.** The agents, data clients, MCP servers
> and dashboard are built in later phases. See [the implementation plan](docs/IMPLEMENTATION_PLAN.md).

> ⚠️ Educational project. Not investment advice. No trading or personalised recommendations.

## Architecture (target)

```mermaid
flowchart LR
    UI[Streamlit dashboard] --> SUP[Supervisor agent]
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
    CR -->|approved| OUT[Memo + citations]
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
* A small CLI, 45 unit tests, lint + strict type checks, and a GitHub Actions workflow.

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
uv run pytest                # runs the tests
```

Open the folder in VS Code and accept the recommended extensions (Python, Ruff, Mypy).
Pick `.venv/bin/python` as the interpreter if prompted.

## Project layout

```
src/finsight/
  config.py            settings from env vars (SecretStr for keys)
  logging_config.py    logging with secret redaction
  evidence_store.py    evidence registry + citation checks
  models/              Pydantic domain models
  demo/                demo-mode loader + synthetic fixture
  cli.py               `finsight` command
scripts/make_demo_fixture.py   regenerates the synthetic fixture
tests/unit/            unit tests
docs/                  plan and per-phase reports
```

## Data sources

Free sources only: SEC EDGAR (filings and XBRL, requires a contact email in the User-Agent),
Stooq (historical prices), and earnings transcripts only where access is permitted; when a
transcript is not available the memo says so instead of guessing.

## Demo data notice

Everything under `src/finsight/demo/fixtures/` is **synthetic**. Demo Analytics Corp. is a
fictional company; its filings, numbers, quotes and prices are invented and every item is
labelled `is_demo=true` with a `demo://` URL.

## License

MIT

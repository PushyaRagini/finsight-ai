# FinSight AI — Multi-Agent Financial Research Analyst

FinSight AI researches US-listed companies and writes **evidence-grounded research memos**.
Seven agents gather SEC filings, earnings commentary and market data through MCP servers,
deterministic Python computes every number, a writer agent drafts the memo, and a Critic
agent checks every claim against the retrieved evidence before anything is shown.

> ⚠️ Educational project. Not investment advice. No trading and no personalised
> recommendations. Every memo carries a disclaimer.

**Status:** all 7 planned phases are complete ([plan](docs/IMPLEMENTATION_PLAN.md)). Live
Claude calls have not been tested yet (see [Limitations](#limitations)).

## What it does

* **Ticker in, memo out.** You type a ticker and get a memo with a summary, sections,
  bull and bear findings, a table of the calculations used, data gaps and numbered sources.
* **Every claim is labelled** as a *Fact* (a source states it), a *Calculation* (FinSight
  computed it from cited data) or an *Interpretation* (judgement built on named claims).
* **No invented numbers or citations.** The Critic checks in code that every cited source
  was actually retrieved, that every %, $ and x value matches a source, and that
  interpretations add no new numbers. Claims that still fail after two revisions are
  removed, and the memo says so.
* **Safe with untrusted text.** Retrieved documents are sanitised, scanned for prompt
  injection, wrapped as data for the model, and flagged passages are never used.
* **Free data:** SEC EDGAR, Stooq prices (free key), and transcripts you may use or the
  SEC-filed earnings release. When a source is down, the memo says what is missing.
* **Demo mode** runs everything offline on a clearly labelled synthetic company.

## Architecture

```mermaid
flowchart LR
    UI[Streamlit dashboard / CLI] --> SUP[Supervisor]
    SUP -->|parallel| SEC[SEC research]
    SUP -->|parallel| ERN[Earnings]
    SUP -->|parallel| MKT[Market research]
    SEC <-->|MCP| SECS[(SEC EDGAR server)]
    ERN <-->|MCP| TRS[(Commentary server)]
    MKT <-->|MCP| MKS[(Market data server)]
    SEC & ERN & MKT --> ES[(Shared state +<br/>evidence store)]
    ES --> FIN[Financial analysis<br/>deterministic Python]
    FIN --> WR[Memo writer<br/>Claude]
    WR --> CR{Critic<br/>code checks + Claude review}
    CR -->|failed claims,<br/>max 2 revisions| WR
    CR -->|approved or<br/>revisions used up| FINAL[Finalize:<br/>drop unverified claims]
    FINAL --> OUT[Memo + citations]
    OUT --> DB[(Run history<br/>SQLite / PostgreSQL)]
    OUT --> UI
```

| Layer | Technology | Where |
|---|---|---|
| Agents and workflow | LangGraph 1.3 (shared state, parallel fan-out, conditional routing, bounded loop) | `src/finsight/agents/` |
| Language model | Claude via the official `anthropic` SDK (structured output, adaptive thinking, fallbacks); optional OpenAI-compatible endpoint; offline demo writer | `src/finsight/llm/` |
| Tools | Three MCP servers + a validating client (official `mcp` SDK) | `src/finsight/mcp_servers/`, `mcp_client.py` |
| Data | SEC EDGAR, Stooq, transcripts / 8-K releases; rate limits, retries, SQLite cache | `src/finsight/data/` |
| Numbers | Deterministic metrics with formulas and evidence trails; rule-based risk flags | `src/finsight/analysis/` |
| UI | Streamlit + Plotly | `src/finsight/ui/` |
| Storage | SQLAlchemy 2.1; SQLite default, PostgreSQL option | `src/finsight/storage.py` |
| Evals | Planted-error Critic eval + end-to-end scenarios | `src/finsight/evals/` |

More detail: [agents](docs/agents.md), [MCP](docs/mcp.md), [metrics](docs/metrics.md),
[transcripts](docs/transcripts.md), and one report per phase in [docs/phases](docs/phases).

## Quick start (Mac + VS Code)

```bash
# 1. Install uv (Python package manager) once
curl -LsSf https://astral.sh/uv/install.sh | sh

# 2. Get the code and install dependencies (uv downloads Python 3.12 if needed)
git clone https://github.com/PushyaRagini/finsight-ai.git
cd finsight-ai
uv sync

# 3. Try it in demo mode (no keys needed)
uv run finsight ui                       # dashboard at http://localhost:8501
uv run finsight research DEMO --out demo_memo.md
uv run finsight history                  # saved runs
uv run finsight eval                     # evaluation suite
uv run pytest                            # tests
```

Open the folder in VS Code and accept the recommended extensions (Python, Ruff, Mypy).
Pick `.venv/bin/python` as the interpreter if prompted.

### Other commands

| Command | What it does |
|---|---|
| `finsight info` | Shows the configuration (never prints secret values) |
| `finsight fetch TICKER` | Runs every data source and summarises what came back |
| `finsight mcp-check TICKER` | Launches the MCP servers over stdio and calls every tool |
| `finsight analyze TICKER` | Prints all metrics and risk flags |
| `finsight history --show RUN_ID` | Prints a saved memo |

### Live mode

```bash
cp .env.example .env
```

Then set in `.env`:

* `FINSIGHT_DEMO_MODE=false`
* `FINSIGHT_SEC_USER_AGENT="FinSightAI you@example.com"` (the SEC requires a contact email)
* `FINSIGHT_LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY=...` from the
  the Claude Console. API usage is billed by Anthropic.
* Optional: `FINSIGHT_STOOQ_API_KEY` (free) for prices.

```bash
uv run finsight research AAPL --out aapl_memo.md
```

### Docker

```bash
docker compose up                       # dashboard at http://localhost:8501, demo mode
```

Put your settings in `.env` for live mode; the file is read at run time and never copied
into the image. For PostgreSQL run history, use `docker compose --profile postgres up`
and set `FINSIGHT_DATABASE_URL=postgresql://finsight:finsight-local@db:5432/finsight`.
The compose file only listens on `127.0.0.1` and its database password is for local use.

## Evaluation

`finsight eval` runs two suites on the synthetic demo data and writes a Markdown and
JSON report. CI runs it on every push. Latest report: [docs/eval-report.md](docs/eval-report.md).

* **Critic, planted errors:** one error at a time is planted in a verified memo: a wrong
  percentage, a fabricated source, an unknown or uncomputed metric, a citation of the
  prompt-injection passage, a new number in an interpretation, and advice wording.
  Result: 56 of 56 caught, 0 correct claims wrongly rejected.
* **Known blind spot, measured on purpose:** changing "grew" to "fell" while keeping
  the right number is **not** caught (0 of 2). The code checks verify numbers, not the
  meaning of the words around them.
* **End-to-end scenarios:** normal run, a writer that keeps making the same error,
  no transcript, a price-provider outage, and unknown or malformed tickers. Each ends with
  the expected status, 100% citation and metric accuracy, no unsupported claims in
  published memos, and the injection passage never cited or echoed.

These numbers come from the **offline demo writer**, so they measure the pipeline's
grounding and safety checks, not Claude's writing. Running `finsight eval` with
`FINSIGHT_LLM_PROVIDER=anthropic` evaluates Claude on the same scenarios (billed calls).

## Testing and CI

* `uv run pytest`: unit, integration (MCP servers as real subprocesses, the full graph,
  the Streamlit page via `AppTest`) and eval tests. PostgreSQL tests run when
  `TEST_POSTGRES_URL` is set. Live SEC tests are opt-in (`-m network`).
* Ruff (format and lint) and mypy in strict mode.
* GitHub Actions: lint, types, tests against a PostgreSQL service, the eval suite, and a
  Docker build with a smoke test. Nothing is pushed or deployed.

## Project layout

```
src/finsight/
  agents/          the seven agents, Critic checks, prompts, LangGraph graph
  llm/             Claude, OpenAI-compatible and offline demo providers
  mcp_servers/     MCP servers exposing the data sources as tools
  mcp_client.py    MCP client used by the agents (re-validates every result)
  data/            HTTP layer, SEC / Stooq / commentary clients, demo sources
  analysis/        deterministic metrics and risk flags
  security/        prompt-injection sanitising and detection
  models/          Pydantic domain models (evidence, facts, claims, memo, critic)
  ui/              Streamlit dashboard and its table/chart helpers
  evals/           evaluation suites and report
  storage.py       run history (SQLAlchemy)
  report.py        Markdown memo renderer
  config.py        settings from environment variables (keys are SecretStr)
  demo/            synthetic demo fixture
tests/             unit, integration, UI and eval tests
docs/              design notes, per-phase reports, latest eval report
```

## Security notes

* API keys come only from environment variables or `.env` (git-ignored), are stored as
  `SecretStr`, are masked in logs, and are never passed to MCP server subprocesses.
* Retrieved text is untrusted: sanitised, scanned, wrapped as data, and excluded when
  flagged. Model output is schema-validated and checked by the Critic.
* The Docker image runs as a non-root user and contains no secrets.

## Limitations

* **Live Claude has not been tested.** The Claude provider is tested against a fake client
  only. The first run with a real key is its first live test, and prompts may need tuning.
* Stooq prices need a free key and were not testable from the build environment; without
  prices, market and valuation metrics show n/a.
* The Critic checks numbers and citations, not wording (see the blind spot above).
* Metrics use reported XBRL tags; some industries (e.g. banks) show n/a for metrics like
  gross margin.
* One research run at a time per dashboard tab; the history schema has no migrations yet.

## Demo data notice

Everything under `src/finsight/demo/fixtures/` is **synthetic**. Demo Analytics Corp. is a
fictional company; its filings, numbers, quotes and prices are invented, and every item
is labelled `is_demo=true` with a `demo://` URL.

## License

MIT

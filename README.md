# FinSight AI — Multi-Agent Financial Research Analyst

**A LangGraph multi-agent system that researches US public companies from SEC filings and
writes research memos where every number is traceable to a source and checked by a Critic
agent before it is shown.**

![Python 3.12](https://img.shields.io/badge/python-3.12-blue)
![LangGraph](https://img.shields.io/badge/LangGraph-1.3-green)
![MCP](https://img.shields.io/badge/MCP-2.4-purple)
![Tests](https://img.shields.io/badge/tests-204%20passing-brightgreen)
![License: all rights reserved](https://img.shields.io/badge/license-all%20rights%20reserved-lightgrey)

Runs **free and offline in demo mode** (no API keys). Claude is an optional live writer.

![FinSight AI dashboard](docs/images/01-overview.png)

> ⚠️ Educational portfolio project. Not investment advice: no trading signals, no price
> targets, no personalised recommendations. Every memo carries a disclaimer.

---

## Why this project is interesting

LLMs are good at writing and bad at being trusted with numbers. FinSight AI is built
around one question: **how do you stop an AI research assistant from making things up?**

| Problem | What FinSight AI does |
|---|---|
| LLMs invent numbers | All arithmetic is done in Python. The writer may only *cite* computed metrics by name. |
| LLMs invent sources | Every claim must cite evidence ids that were actually retrieved. The Critic rejects anything else. |
| Facts and opinions blur together | Each claim is labelled **Fact**, **Calculation** or **Interpretation**, with its own grounding rule. |
| Retrieved documents can contain prompt injection | Text is sanitised, scanned, wrapped as untrusted data, and flagged passages are never used. |
| "Trust me, it works" | An eval suite plants errors in memos and measures how many the Critic catches, including one known blind spot. |

## Architecture

```mermaid
flowchart LR
    UI[Streamlit dashboard / CLI] --> G

    subgraph G[LangGraph workflow]
        SUP[Supervisor] -->|parallel| SEC[SEC research]
        SUP -->|parallel| ERN[Earnings]
        SUP -->|parallel| MKT[Market research]
        SEC & ERN & MKT --> FIN[Financial analysis<br/>pure Python]
        FIN --> WR[Memo writer<br/>LLM]
        WR --> CR{Critic<br/>code checks + LLM review}
        CR -->|failed claims, max 2 revisions| WR
        CR --> FZ[Finalize]
    end

    SEC <-->|MCP| S1[(SEC EDGAR server)]
    ERN <-->|MCP| S2[(Commentary server)]
    MKT <-->|MCP| S3[(Market data server)]
    S1 --> EDGAR[(SEC EDGAR API<br/>free)]
    FZ --> OUT[Memo + citations] --> DB[(SQLite history)]
```

**Seven agents, three of which use an LLM:**

| Agent | Job | LLM? |
|---|---|---|
| Supervisor | Validates the ticker, resolves the company, fans out research | no |
| SEC research | Filings list and XBRL financial facts from SEC EDGAR | no |
| Earnings | Extracts management commentary from transcripts or the 8-K earnings release | yes |
| Market research | Daily prices | no |
| Financial analysis | ~15 metric types per year (growth, margins, cash flow, leverage, valuation) with formulas and evidence | no |
| Memo writer | Drafts labelled claims that cite evidence ids and metric names | yes |
| Critic | Verifies every claim in code, then asks an LLM whether text sources support factual claims | partly |

### How a claim gets verified

```mermaid
sequenceDiagram
    participant W as Memo writer (LLM)
    participant C as Critic (code)
    participant R as Critic (LLM review)
    participant F as Finalize
    W->>C: Draft: "Revenue grew 25.0% in FY2025" cites revenue_growth_fy2025
    C->>C: Metric exists? Computed? Is 25.0% equal to the metric (12.0%)?
    C-->>W: C1 unsupported: numbers not found in the cited sources ['25.0%']
    W->>C: Revision 1: "Revenue grew 12.0% in FY2025"
    C->>R: Do the cited transcript passages support the FACT claims?
    R-->>C: supported
    C->>F: 24/24 claims verified, approved
```

This exact sequence happens in demo mode (the demo writer makes a deliberate mistake in its
first draft so you can watch the loop). If a claim still fails after the last revision, it
is removed, along with any interpretation built on it, and the memo says so.

## Screenshots

| Metrics and charts | Bull vs bear findings |
|---|---|
| ![Charts](docs/images/02-charts.png) | ![Bull vs bear](docs/images/03-bull-bear.png) |
| **Critic results** | **Citations and the blocked injection passage** |
| ![Critic](docs/images/04-critic.png) | ![Citations](docs/images/05-citations.png) |

## Sample output

Terminal output of a demo run ([full file](docs/samples/demo_cli_output.txt)):

```text
[supervisor        ] succeeded Resolved Demo Analytics Corp.; dispatching SEC, earnings and market research in parallel
[earnings          ] succeeded 4 passages, 1 excluded (flagged for possible prompt injection); 6 points extracted
[market_research   ] succeeded 260 daily prices
[sec_research      ] succeeded 5 filings, 43 XBRL facts
[financial_analysis] succeeded 49 metrics computed, 0 risk flags
[memo_writer       ] succeeded Draft 0 with 24 claims
[critic            ] degraded  Revision 0: 23/24 claims verified, 1 failed
[memo_writer       ] succeeded Draft 1 with 24 claims
[critic            ] succeeded Revision 1: 24/24 claims verified, approved
```

An excerpt from the memo ([full memo](docs/samples/demo_memo.md)):

```markdown
## Growth
- **C8** *Fact*: Reported revenue for FY2025 was $1.55B. — [7]
- **C4** *Calculation*: Revenue growth was 15.0% in FY2024. — `revenue_growth_fy2024`
- **C5** *Interpretation*: Revenue growth slowed compared with the prior year. — →C4 →C1
```

`[7]` is a numbered source (an SEC filing), `revenue_growth_fy2024` is a metric computed in
Python with its formula shown in the memo, and `→C4 →C1` names the claims an
interpretation is based on.

## Quick start

Requirements: macOS, Linux or Windows (WSL), and [uv](https://docs.astral.sh/uv/).

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh     # install uv once
git clone https://github.com/PushyaRagini/finsight-ai.git
cd finsight-ai
uv sync                                             # installs Python 3.12 + dependencies

uv run finsight ui                                  # dashboard at http://localhost:8501
```

In the dashboard, press **Run research** with the ticker `DEMO`. Everything runs offline on
a clearly labelled fictional company. Other commands:

| Command | What it does |
|---|---|
| `uv run finsight research DEMO --out memo.md` | Full workflow in the terminal, memo to a file |
| `uv run finsight eval` | Runs the evaluation suite and writes a report |
| `uv run finsight history` | Lists saved runs (`--show RUN_ID` prints one) |
| `uv run finsight analyze DEMO` | Prints all computed metrics and risk flags |
| `uv run finsight mcp-check DEMO` | Launches the MCP servers as subprocesses and calls every tool |
| `uv run pytest` | Runs the tests |

### Optional: live data and Claude

```bash
cp .env.example .env
```

Then edit `.env`:

```bash
FINSIGHT_DEMO_MODE=false
FINSIGHT_SEC_USER_AGENT="FinSightAI your-email@example.com"   # SEC asks for a contact email
FINSIGHT_LLM_PROVIDER=anthropic
ANTHROPIC_API_KEY=...                  # from the Claude Console; API usage is billed
# FINSIGHT_STOOQ_API_KEY=...           # optional free key for price data
```

```bash
uv run finsight research AAPL --out aapl_memo.md
```

SEC EDGAR is free and needs no key. Without a Stooq key the memo states that prices were
unavailable and market metrics show n/a. Any OpenAI-compatible endpoint can also be used
as the writer (`FINSIGHT_LLM_PROVIDER=openai_compatible`).

### Optional: Docker

```bash
docker compose up        # dashboard at http://localhost:8501
```

## Evaluation

`finsight eval` runs on every CI build. Latest report: [docs/eval-report.md](docs/eval-report.md).

**Critic, planted errors.** One error at a time is planted in a verified memo, and the
Critic must reject the broken claim without rejecting correct ones:

| Planted error | Caught |
|---|---|
| A percentage that differs from the computed metric | 10 / 10 |
| A citation of a source that was never retrieved | 6 / 6 |
| A metric that doesn't exist | 10 / 10 |
| A metric that couldn't be computed (n/a) | 10 / 10 |
| A citation of the prompt-injection passage | 6 / 6 |
| An interpretation that invents a number | 4 / 4 |
| Investment-advice wording | 10 / 10 |
| **Known blind spot:** right number, wrong direction ("grew" → "fell") | **0 / 2** |

Correct claims wrongly rejected: 0. The blind spot is reported on purpose: the code checks
verify numbers and citations, not the meaning of the surrounding words.

**End-to-end scenarios:** normal run, a writer that repeats its mistake, no transcript, a
price-data outage, and unknown or malformed tickers. All end with the expected status,
100% citation accuracy, and no unsupported claims in published memos.

These results use the offline demo writer, so they measure the pipeline's checks, not
Claude's writing quality. Run `finsight eval` with `FINSIGHT_LLM_PROVIDER=anthropic` to
evaluate Claude on the same scenarios.

## Tech stack

| Area | Choice | Why |
|---|---|---|
| Orchestration | LangGraph 1.3 | Explicit graph: parallel branches, conditional routing, bounded loops |
| LLM | Claude via the official `anthropic` SDK; demo and OpenAI-compatible providers | Structured output validated by Pydantic; works offline in demo mode |
| Tools | Model Context Protocol (official `mcp` SDK) | Data sources exposed as standard, reusable tool servers |
| Data | SEC EDGAR (XBRL), Stooq, 8-K earnings releases | Free, official sources |
| Validation | Pydantic 2 | Every boundary is typed: tool results, LLM output, memos |
| UI | Streamlit + Plotly | Fast to build, live progress, downloadable memo |
| Storage | SQLite via SQLAlchemy | Zero-setup run history |
| Quality | pytest, ruff, mypy (strict), GitHub Actions | 204 tests, lint and type checks, eval suite and Docker build in CI |

## Project structure

```
src/finsight/
  agents/          the seven agents, Critic checks, prompts, LangGraph graph
  llm/             Claude, OpenAI-compatible and offline demo providers
  mcp_servers/     MCP servers for SEC, market data and commentary
  mcp_client.py    MCP client used by the agents (re-validates every result)
  data/            HTTP client with rate limiting, retries and caching; data sources
  analysis/        deterministic metrics and risk flags
  security/        prompt-injection sanitising and detection
  models/          Pydantic models: evidence, facts, claims, memo, critic report
  ui/              Streamlit dashboard
  evals/           evaluation suites
  storage.py       run history
  report.py        Markdown memo renderer
tests/             unit, integration, UI and eval tests
docs/              learning guide, design notes, samples, screenshots
```

## Documentation

* **[Learning guide](docs/LEARNING_GUIDE.md)**: every component explained simply, then
  technically, with design decisions and interview questions.
* [Agents and workflow](docs/agents.md) · [MCP servers](docs/mcp.md) ·
  [Metrics catalogue](docs/metrics.md) · [Transcripts policy](docs/transcripts.md)
* Build log, one report per phase: [docs/phases](docs/phases)

## Limitations

* **Live Claude output has not been evaluated yet.** The Claude provider is tested against
  a fake client (request shape, refusals, truncation, errors), not real responses.
* Live price data needs a free Stooq key and wasn't testable from the build environment.
* The Critic checks numbers and citations, not wording (see the blind spot above).
* Metrics come from standard XBRL tags, so some industries (e.g. banks) show n/a for
  metrics like gross margin.

## Demo data notice

Everything in `src/finsight/demo/fixtures/` is **synthetic**. Demo Analytics Corp. is a
fictional company: its filings, numbers, quotes and prices are invented, and every item is
labelled `is_demo=true` with a `demo://` URL. The fixture includes a planted
prompt-injection passage to demonstrate the defences.

## License

Copyright (c) 2026 PushyaRagini. All rights reserved. You may view and run this project to
evaluate my work; copying, modifying or redistributing it requires my written permission.
See [LICENSE](LICENSE).

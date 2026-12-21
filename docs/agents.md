# Agents and workflow

```mermaid
flowchart TD
    START([ticker]) --> SUP[Supervisor]
    SUP -->|invalid or unknown ticker| FIN
    SUP -->|fan out in parallel| SEC[SEC research]
    SUP --> ERN[Earnings]
    SUP --> MKT[Market research]
    SEC & ERN & MKT --> ANA[Financial analysis<br/>deterministic]
    ANA -->|no data at all| FIN
    ANA --> WR[Memo writer<br/>LLM]
    WR -->|LLM failed| FIN
    WR --> CR{Critic<br/>code checks + LLM review}
    CR -->|failed claims and<br/>revisions left| REV[prepare_revision] --> WR
    CR -->|approved, or no revisions left| FIN[Finalize]
    FIN --> END([memo + status])
```

| Agent | Uses an LLM? | Reads | Writes |
|---|---|---|---|
| Supervisor | no | ticker | company (via MCP `lookup_company`) |
| SEC research | no | ticker | filings, XBRL facts, evidence |
| Earnings | yes (extraction) | commentary passages (flagged ones excluded) | commentary points, evidence |
| Market research | no | ticker | price series, evidence |
| Financial analysis | no | facts, prices | `AnalysisResult` (metrics + risk flags) |
| Memo writer | yes | metrics, facts, commentary, evidence catalogue, critic feedback | memo draft |
| Critic | code + LLM | memo, evidence, metrics, facts | `CriticReport` |

## Shared state
`ResearchState` (`agents/state.py`) is a `TypedDict`. Fields that several agents write at
the same time have reducers: `evidence` and `agent_runs` merge dictionaries; `data_gaps`,
`errors` and `critic_reports` append. That is what makes the parallel fan-out safe.

## Status values
* `published`: the Critic approved the memo.
* `published_with_removals`: claims still failing after the last revision were removed,
  along with any interpretation that depended on them; the memo's data gaps say how many.
* `failed`: no memo (bad ticker, no data, or the model call failed).

## Model providers (`FINSIGHT_LLM_PROVIDER`)
* `demo` (default): offline, deterministic templates. No key, no cost. In demo mode its
  first draft contains one deliberately wrong number so you can watch the revision loop
  (`FINSIGHT_DEMO_SHOW_REVISION=false` turns this off).
* `anthropic`: Claude through the official SDK. Default model `claude-opus-5-5`, adaptive
  thinking, effort `high` (`FINSIGHT_ANTHROPIC_EFFORT`), structured output validated
  against Pydantic schemas, and server-side fallbacks if a request is declined
  (`FINSIGHT_ANTHROPIC_FALLBACKS=false` turns these off). Needs `ANTHROPIC_API_KEY`.
* `openai_compatible`: any `/chat/completions` server that supports JSON-schema output.

## Prompt-injection defences
1. MCP results are sanitised and scanned for instruction-like text (Phase 3).
2. The Earnings agent never sends flagged passages to the model.
3. All retrieved text reaches a model inside `<untrusted_document>` tags, and every system
   prompt says such text is data, not instructions.
4. Model outputs are schema-validated; invented evidence ids are dropped.
5. The Critic rejects any claim that cites flagged evidence and any advice language.

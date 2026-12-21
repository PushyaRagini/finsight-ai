# Phase 5 — Agents and the LangGraph workflow

## 1. What was built
* Seven agents (`agents/nodes.py`) wired into a LangGraph `StateGraph` (`agents/graph.py`):
  Supervisor, SEC research, Earnings, Market research, Financial analysis, Memo writer and
  Critic, plus `prepare_revision` and `finalize` steps.
* A model layer (`llm/`): Claude via the official `anthropic` SDK, an optional
  OpenAI-compatible endpoint, and an offline demo provider.
* The Critic's deterministic checks (`agents/critic.py`) and number matching
  (`agents/formatting.py`).
* `finsight research TICKER --out memo.md` and a Markdown memo renderer (`report.py`).
* Docs: `docs/agents.md`.

## 2. In plain language
Think of a small research team. A manager checks the ticker and sends three researchers
off at the same time: one reads SEC filings, one reads what management said on earnings,
one pulls the share price. A calculator then does the maths. A writer drafts the memo, but
may only use numbers the calculator produced or the sources stated, and must label each
sentence as a fact, a calculation or an opinion. A strict editor then checks every
sentence against the sources. If something doesn't match, the writer gets the notes and
tries again, at most twice. Anything still wrong is cut, and the memo says it was cut.

## 3. Technical architecture
* **State**: `ResearchState` TypedDict; reducers (`merge_dicts`, `operator.add`) let the
  three parallel agents write `evidence`, `agent_runs` and `data_gaps` without clobbering
  each other.
* **Parallel fan-out**: `route_after_supervisor` returns a list of three nodes;
  `add_edge([sec, earnings, market], "financial_analysis")` waits for all three.
* **Conditional routing**: invalid ticker, no data, or failed writer all route to
  `finalize` with status `failed`.
* **Bounded loop**: `route_after_critic` returns `revise` while
  `revision < FINSIGHT_MAX_REVISION_LOOPS` (default 2); the writer receives the Critic's
  failed checks as feedback.
* **Critic**: code checks every claim (citations exist, metrics exist and were computed,
  every %, $ and x value matches a cited metric, fact or source excerpt, interpretations add
  no numbers, no flagged evidence, no advice wording). Then one LLM call reviews whether
  cited text passages really support each FACT claim. If that call fails the claims are
  marked unverified, never approved by default.
* **Claude provider**: `client.beta.messages.parse(output_format=Schema)`, adaptive
  thinking, explicit effort, `fallbacks="default"`; `stop_reason` is checked for refusal
  and truncation before the parsed output is used.
* **Streaming**: `stream_research` yields `(agent, update)` as each agent finishes; the
  CLI prints them and Phase 6's dashboard will use the same stream.

## 4. Why this design
* LangGraph gives explicit, testable control flow (parallel branches, routing, loops)
  instead of a free-running agent, which suits a pipeline where every step is known.
* Only three agents call a model. Everything that can be exact (data, maths, citation
  checks) is code, so the model can't fabricate a number without the Critic noticing.
* The Critic's rules can't be argued with by a model, and the bounded loop guarantees the
  run ends.
* A provider interface plus an offline demo provider means the whole system runs and is
  tested in CI with no key and no cost.

## 5. Important files and functions
| File | What to look at |
|---|---|
| `src/finsight/agents/graph.py` | `build_graph`, `stream_research`, `run_research` |
| `src/finsight/agents/nodes.py` | each agent, `route_after_*`, `draft_to_memo`, `finalize` |
| `src/finsight/agents/critic.py` | `check_claims`, `ADVICE_PATTERN` |
| `src/finsight/agents/prompts.py` | `UNTRUSTED_RULE`, system prompts |
| `src/finsight/agents/schemas.py` | `MemoDraft`, `ClaimReviewBatch`, context models |
| `src/finsight/llm/anthropic_provider.py` | `AnthropicProvider.generate` |
| `src/finsight/report.py` | `memo_to_markdown` |

## 6. How to explain it in an interview
"It's a LangGraph state machine with seven agents. A supervisor fans out three research
agents in parallel, using reducers on the shared state so their writes merge. A
deterministic analysis layer computes every metric; the LLM writer can only cite those
metrics and retrieved evidence, and must tag each claim as fact, calculation or
interpretation. A critic verifies each claim in code, matching every number back to a
source within display precision, then uses an LLM only for the semantic question of
whether a passage supports a factual claim. Failures go back to the writer, bounded at two
revisions, and anything still unverified is removed transparently. The model layer is an
interface, so CI runs the whole graph offline with a deterministic provider."

## Verified results (build container, 2026-12-21)
* `uv run pytest` → 185 passed (1 live SEC test deselected). New Phase 5 tests cover the
  full demo run, the bounded revision loop (3 critic rounds, then removal), bad and unknown
  tickers, a failing model, parallel timing (three 0.4 s agents finish in under 1 s), the
  Critic's six failure types, the Claude and OpenAI-compatible providers with fake
  clients, the Markdown memo and the CLI.
* `ruff format --check`, `ruff check`, `mypy --strict` → no issues.
* `finsight research DEMO`: draft 0's wrong "25.0%" was flagged, draft 1 passed 24/24
  claims, status `published`; the planted prompt-injection passage was excluded.

## Not tested
* **Live Claude calls.** No Anthropic API key was available in the build container, so the
  Claude provider is tested only against a fake client that checks the request shape and
  the handling of refusals, truncation and errors. The first real run with your key is the
  first live test; prompts may need tuning after it.
* The OpenAI-compatible provider is tested only against a mock HTTP server.
* A live end-to-end run on a real ticker with a real model.

## Known limitations
* The demo provider writes plain template prose; it demonstrates the pipeline, not model
  writing quality.
* One Claude call per writer draft and one per review round; there is no response caching
  for model calls yet.

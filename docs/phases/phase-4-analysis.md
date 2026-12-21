# Phase 4 — Deterministic financial analysis

## 1. What was built
`finsight.analysis`: about 15 kinds of financial metric per fiscal year (growth,
margins, returns, free cash flow, leverage), market metrics (return, volatility, drawdown,
P/E), and 13 rule-based risk flags. Also `finsight analyze TICKER` and a metric catalogue
(`docs/metrics.md`).

## 2. In plain language
This is the calculator. It takes the numbers the company reported and does the maths a
human analyst would do: how fast is revenue growing, how much of each dollar becomes
profit, how much cash is left after investment, how much debt is there. Every answer shows
its working (the formula) and says which filing each input came from. If a number is
missing, for example banks don't report "gross profit", the calculator says "n/a" and
explains why instead of guessing. Simple rules then raise warnings, such as "the company
lost money" or "debt is more than four times equity".

## 3. Technical architecture
* `FactsTable` indexes facts by (concept, fiscal year) and by quarter.
* `metrics.py` builds every metric from small primitives (`ratio`, `growth`, `cagr`,
  `difference`). Inputs are `_Input(label, value, evidence_ids)`, made from a fact or from
  an earlier metric, so derived metrics (FCF margin) keep the evidence of *all* inputs.
  Missing inputs, zero or negative denominators and non-finite results give `value=None`
  with a `note` and no evidence ids.
* `market_metrics` works on a `PriceSeries`: sample stdev of log returns × √252, running-max
  drawdown, P/E from the latest FY diluted EPS.
* `risk.py` holds a declarative `RULES` table plus a margin-compression check; each
  `RiskFlag` lists the metrics it is based on.
* `analyze()` returns an `AnalysisResult` (metrics, flags, notes on what was skipped).

## 4. Why this design
* LLMs are unreliable at arithmetic, so all numbers are computed in code and the LLM
  (Phase 5) may only *cite* these metrics by name. The Critic can then check them exactly.
* Audit trails (formula + evidence ids) make every number traceable back to a filing.
* "n/a with a reason" is safer than a plausible-looking wrong number.
* Pure functions with no I/O are trivial to unit-test with hand-calculated values.

## 5. Important files and functions
| File | What to look at |
|---|---|
| `src/finsight/analysis/metrics.py` | `_Input`, `ratio`, `growth`, `fundamental_metrics`, `market_metrics` |
| `src/finsight/analysis/risk.py` | `RULES`, `evaluate_risks` |
| `src/finsight/analysis/engine.py` | `analyze` |
| `src/finsight/models/financials.py` | `CalculatedMetric`, `RiskFlag`, `AnalysisResult` |

## 6. How to explain it in an interview
"I keep the LLM away from arithmetic. A deterministic analysis layer computes the metrics,
each with its formula and the evidence ids of its inputs, including derived metrics like
FCF margin, which inherit the evidence of every input. Undefined cases such as negative
denominators or missing tags return None with a reason rather than a number. Risk flags are
declarative threshold rules, so every warning in a memo can be explained and tested."

## Verified results (build container, 2026-12-21)
* `uv run pytest` → 152 passed (1 live test deselected), including 14 demo metrics
  checked against hand calculations and closed-form checks of volatility and drawdown.
* `ruff check`, `ruff format --check`, `mypy --strict` → no issues.
* Manual `finsight analyze` with live SEC data: AAPL FY2026 revenue growth 15.1% and gross
  margin 48.8% match the reported figures (478.83B vs 416.16B; 233.6B / 478.83B). For JPM,
  bank-inapplicable metrics (gross margin, capex-based FCF) correctly show n/a.

## Known limitations
* Return on equity and assets use year-end balances (not averages).
* Market and valuation metrics need prices, which need a Stooq key (see Phase 2).
* Industry-specific metrics (e.g. bank net interest margin) are not included yet.

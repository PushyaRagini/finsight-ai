"""Entry point of the Financial Analysis step: facts + prices in, metrics + risk flags out."""

from __future__ import annotations

from collections.abc import Iterable

from finsight.analysis.facts_table import FactsTable
from finsight.analysis.metrics import fundamental_metrics, market_metrics
from finsight.analysis.risk import evaluate_risks
from finsight.models import AnalysisResult, FinancialFact, PriceSeries


def analyze(
    ticker: str,
    facts: Iterable[FinancialFact],
    prices: PriceSeries | None = None,
    *,
    max_years: int = 3,
) -> AnalysisResult:
    table = FactsTable(facts)
    latest_fy = table.latest_fiscal_year()
    result = AnalysisResult(ticker=ticker.upper())
    if latest_fy is None:
        result.notes.append("No annual financial facts were available; fundamentals skipped.")
    else:
        result.metrics.extend(fundamental_metrics(table, max_years=max_years))
    if prices is None:
        result.notes.append(
            "Price history was unavailable; market and valuation metrics were skipped."
        )
    else:
        result.metrics.extend(market_metrics(prices, table))
    missing = sorted(m.name for m in result.metrics if m.value is None)
    if missing:
        result.notes.append(
            f"{len(missing)} metrics could not be computed (see each metric's note)."
        )
    result.risk_flags.extend(evaluate_risks(result, latest_fy))
    return result

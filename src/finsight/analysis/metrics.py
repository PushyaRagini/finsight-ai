"""Deterministic financial metrics.

Every function here is plain arithmetic on reported facts or prices: no LLM, no guessing.
Each result is a ``CalculatedMetric`` that records the formula and the evidence ids of its
inputs, so anyone can recompute it. When an input is missing or a calculation is
meaningless (e.g. dividing by zero or a negative base), the metric's value is ``None`` and
``note`` says why. A missing number is reported as missing, never filled in.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from finsight.analysis.facts_table import FactsTable
from finsight.models import CalculatedMetric, FinancialFact, PriceSeries

TRADING_DAYS = 252


@dataclass(frozen=True)
class _Input:
    """One input to a calculation: a reported fact or a previously computed metric."""

    label: str
    value: float | None
    evidence_ids: tuple[str, ...] = ()

    @classmethod
    def of_fact(cls, label: str, fact: FinancialFact | None) -> _Input:
        if fact is None:
            return cls(label, None)
        return cls(label, fact.value, (fact.evidence_id,))

    @classmethod
    def of_metric(cls, label: str, metric: CalculatedMetric) -> _Input:
        return cls(label, metric.value, tuple(metric.input_evidence_ids))


def _ids(inputs: Sequence[_Input]) -> list[str]:
    return sorted({eid for i in inputs for eid in i.evidence_ids})


def _metric(
    name: str,
    label: str,
    value: float | None,
    unit: str,
    formula: str,
    category: str,
    period: str | None,
    inputs: Sequence[_Input] = (),
    *,
    note: str | None = None,
    evidence_ids: list[str] | None = None,
) -> CalculatedMetric:
    if value is not None and (math.isnan(value) or math.isinf(value)):
        value, note = None, note or "result was not a finite number"
    if value is None:
        evidence_ids = []
    return CalculatedMetric(
        name=name,
        label=label,
        value=value,
        unit=unit,
        formula=formula,
        category=category,
        period=period,
        note=note,
        input_evidence_ids=evidence_ids if evidence_ids is not None else _ids(inputs),
    )


def _check_inputs(inputs: Sequence[_Input]) -> str | None:
    missing = [i.label for i in inputs if i.value is None]
    return f"missing input: {', '.join(missing)}" if missing else None


def ratio(
    name: str,
    label: str,
    numerator: _Input,
    denominator: _Input,
    *,
    category: str,
    period: str,
    unit: str = "ratio",
) -> CalculatedMetric:
    """numerator / denominator. Undefined when the denominator is zero or negative."""
    formula = f"{numerator.label} / {denominator.label}"
    args = (name, label, None, unit, formula, category, period)
    if note := _check_inputs((numerator, denominator)):
        return _metric(*args, note=note)
    num, den = numerator.value, denominator.value
    assert num is not None and den is not None
    if den <= 0:
        return _metric(*args, note=f"{denominator.label} is {den:,.2f}; ratio is not meaningful")
    return _metric(
        name, label, num / den, unit, formula, category, period, (numerator, denominator)
    )


def growth(
    name: str, label: str, current: _Input, prior: _Input, *, category: str, period: str
) -> CalculatedMetric:
    """(current - prior) / prior. Undefined when prior is zero or negative."""
    formula = f"({current.label} - {prior.label}) / {prior.label}"
    args = (name, label, None, "ratio", formula, category, period)
    if note := _check_inputs((current, prior)):
        return _metric(*args, note=note)
    cur, pri = current.value, prior.value
    assert cur is not None and pri is not None
    if pri <= 0:
        return _metric(
            *args,
            note=f"{prior.label} is {pri:,.2f}; growth from a non-positive base is not meaningful",
        )
    return _metric(
        name, label, (cur - pri) / pri, "ratio", formula, category, period, (current, prior)
    )


def cagr(
    name: str, label: str, end: _Input, start: _Input, years: int, *, period: str
) -> CalculatedMetric:
    """Compound annual growth rate: (end / start)^(1/years) - 1."""
    formula = f"({end.label} / {start.label})^(1/{years}) - 1"
    args = (name, label, None, "ratio", formula, "growth", period)
    if note := _check_inputs((end, start)):
        return _metric(*args, note=note)
    e, s = end.value, start.value
    assert e is not None and s is not None
    if s <= 0 or e <= 0:
        return _metric(*args, note="CAGR needs positive start and end values")
    return _metric(
        name, label, (e / s) ** (1 / years) - 1, "ratio", formula, "growth", period, (end, start)
    )


def difference(
    name: str,
    label: str,
    a: _Input,
    b: _Input,
    *,
    category: str,
    period: str,
    unit: str = "USD",
) -> CalculatedMetric:
    formula = f"{a.label} - {b.label}"
    if note := _check_inputs((a, b)):
        return _metric(name, label, None, unit, formula, category, period, note=note)
    assert a.value is not None and b.value is not None
    return _metric(name, label, a.value - b.value, unit, formula, category, period, (a, b))


# ---------------------------------------------------------------------------------------
# Fundamental metrics
# ---------------------------------------------------------------------------------------
def fundamental_metrics(table: FactsTable, max_years: int = 3) -> list[CalculatedMetric]:
    out: list[CalculatedMetric] = []
    years = table.fiscal_years("Revenues")[-max_years:] or (
        [y] if (y := table.latest_fiscal_year()) else []
    )

    def fy(concept: str, year: int) -> _Input:
        f = table.annual(concept, year)
        return _Input.of_fact(f"{f.label if f else concept} FY{year}", f)

    for year in years:
        p = f"FY{year}"
        rev, prior_rev = fy("Revenues", year), fy("Revenues", year - 1)
        out += [
            growth(
                f"revenue_growth_fy{year}",
                f"Revenue growth {p}",
                rev,
                prior_rev,
                category="growth",
                period=p,
            ),
            growth(
                f"net_income_growth_fy{year}",
                f"Net income growth {p}",
                fy("NetIncomeLoss", year),
                fy("NetIncomeLoss", year - 1),
                category="growth",
                period=p,
            ),
            growth(
                f"eps_growth_fy{year}",
                f"Diluted EPS growth {p}",
                fy("EarningsPerShareDiluted", year),
                fy("EarningsPerShareDiluted", year - 1),
                category="growth",
                period=p,
            ),
            ratio(
                f"gross_margin_fy{year}",
                f"Gross margin {p}",
                fy("GrossProfit", year),
                rev,
                category="profitability",
                period=p,
            ),
            ratio(
                f"operating_margin_fy{year}",
                f"Operating margin {p}",
                fy("OperatingIncomeLoss", year),
                rev,
                category="profitability",
                period=p,
            ),
            ratio(
                f"net_margin_fy{year}",
                f"Net margin {p}",
                fy("NetIncomeLoss", year),
                rev,
                category="profitability",
                period=p,
            ),
        ]
        fcf = difference(
            f"free_cash_flow_fy{year}",
            f"Free cash flow {p}",
            fy("NetCashProvidedByUsedInOperatingActivities", year),
            fy("PaymentsToAcquirePropertyPlantAndEquipment", year),
            category="cash_flow",
            period=p,
        )
        fcf_in = _Input.of_metric(f"Free cash flow FY{year}", fcf)
        out += [
            fcf,
            ratio(
                f"fcf_margin_fy{year}",
                f"Free cash flow margin {p}",
                fcf_in,
                rev,
                category="cash_flow",
                period=p,
            ),
            ratio(
                f"fcf_conversion_fy{year}",
                f"FCF / net income {p}",
                fcf_in,
                fy("NetIncomeLoss", year),
                category="cash_flow",
                period=p,
            ),
            ratio(
                f"return_on_equity_fy{year}",
                f"Return on equity {p} (year-end equity)",
                fy("NetIncomeLoss", year),
                fy("StockholdersEquity", year),
                category="profitability",
                period=p,
            ),
            ratio(
                f"return_on_assets_fy{year}",
                f"Return on assets {p} (year-end assets)",
                fy("NetIncomeLoss", year),
                fy("Assets", year),
                category="profitability",
                period=p,
            ),
            ratio(
                f"debt_to_equity_fy{year}",
                f"Long-term debt / equity {p}",
                fy("LongTermDebt", year),
                fy("StockholdersEquity", year),
                category="leverage",
                period=p,
                unit="x",
            ),
            ratio(
                f"liabilities_to_assets_fy{year}",
                f"Liabilities / assets {p}",
                fy("Liabilities", year),
                fy("Assets", year),
                category="leverage",
                period=p,
            ),
            ratio(
                f"cash_to_debt_fy{year}",
                f"Cash / long-term debt {p}",
                fy("CashAndCashEquivalentsAtCarryingValue", year),
                fy("LongTermDebt", year),
                category="leverage",
                period=p,
                unit="x",
            ),
        ]

    if len(years) >= 1:
        last = years[-1]
        span = min(3, last - (table.fiscal_years("Revenues") or [last])[0])
        if span >= 2:
            out.append(
                cagr(
                    f"revenue_cagr_{span}y_fy{last}",
                    f"Revenue CAGR, {span} years to FY{last}",
                    fy("Revenues", last),
                    fy("Revenues", last - span),
                    span,
                    period=f"FY{last - span}-FY{last}",
                )
            )

    quarter = table.latest_quarter("Revenues")
    if quarter is not None:
        prior = table.same_quarter_prior_year(quarter)
        label = f"{quarter.fiscal_period} ending {quarter.period_end.isoformat()}"
        out.append(
            growth(
                "revenue_growth_latest_quarter_yoy",
                f"Revenue growth, latest quarter vs year ago ({label})",
                _Input.of_fact(f"Revenue {label}", quarter),
                _Input.of_fact("Revenue same quarter prior year", prior),
                category="growth",
                period=label,
            )
        )
    return out


# ---------------------------------------------------------------------------------------
# Market metrics
# ---------------------------------------------------------------------------------------
def market_metrics(prices: PriceSeries, table: FactsTable | None = None) -> list[CalculatedMetric]:
    pts = prices.points
    ids = [prices.evidence_id]
    period = f"{pts[0].day.isoformat()} to {pts[-1].day.isoformat()}"
    closes = [p.close for p in pts]
    out = [
        _metric(
            "last_close",
            f"Last close ({pts[-1].day.isoformat()})",
            closes[-1],
            prices.currency,
            "close on last trading day",
            "market",
            period,
            evidence_ids=ids,
        ),
        _metric(
            "high_52w",
            "Highest close in period",
            max(closes),
            prices.currency,
            "max(close)",
            "market",
            period,
            evidence_ids=ids,
        ),
        _metric(
            "low_52w",
            "Lowest close in period",
            min(closes),
            prices.currency,
            "min(close)",
            "market",
            period,
            evidence_ids=ids,
        ),
        _metric(
            "price_vs_period_high",
            "Last close vs period high",
            closes[-1] / max(closes) - 1,
            "ratio",
            "last_close / max(close) - 1",
            "market",
            period,
            evidence_ids=ids,
        ),
    ]
    if len(closes) >= 2:
        out.append(
            _metric(
                "price_return_period",
                "Price return over period",
                closes[-1] / closes[0] - 1,
                "ratio",
                "last_close / first_close - 1",
                "market",
                period,
                evidence_ids=ids,
            )
        )
    if len(closes) >= 20:
        log_returns = [math.log(b / a) for a, b in zip(closes, closes[1:], strict=False)]
        mean = sum(log_returns) / len(log_returns)
        var = sum((r - mean) ** 2 for r in log_returns) / (len(log_returns) - 1)
        out.append(
            _metric(
                "volatility_annualized",
                "Annualised volatility (daily log returns)",
                math.sqrt(var) * math.sqrt(TRADING_DAYS),
                "ratio",
                "stdev(ln(close_t / close_t-1)) * sqrt(252)",
                "market",
                period,
                evidence_ids=ids,
            )
        )
    else:
        out.append(
            _metric(
                "volatility_annualized",
                "Annualised volatility",
                None,
                "ratio",
                "stdev(daily log returns) * sqrt(252)",
                "market",
                period,
                note="fewer than 20 prices",
                evidence_ids=[],
            )
        )
    peak, max_dd = closes[0], 0.0
    for c in closes:
        peak = max(peak, c)
        max_dd = min(max_dd, c / peak - 1)
    out.append(
        _metric(
            "max_drawdown",
            "Maximum drawdown",
            max_dd,
            "ratio",
            "min(close / running_max(close) - 1)",
            "market",
            period,
            evidence_ids=ids,
        )
    )

    if table is not None and (year := table.latest_fiscal_year()):
        eps = table.annual("EarningsPerShareDiluted", year)
        formula = f"last_close / diluted EPS FY{year}"
        if eps is None:
            out.append(
                _metric(
                    "pe_ratio",
                    f"P/E (last close / FY{year} diluted EPS)",
                    None,
                    "x",
                    formula,
                    "valuation",
                    f"FY{year}",
                    note="diluted EPS not reported",
                    evidence_ids=[],
                )
            )
        elif eps.value <= 0:
            out.append(
                _metric(
                    "pe_ratio",
                    f"P/E (last close / FY{year} diluted EPS)",
                    None,
                    "x",
                    formula,
                    "valuation",
                    f"FY{year}",
                    note=f"EPS is {eps.value}; P/E is not meaningful",
                    evidence_ids=[],
                )
            )
        else:
            out.append(
                _metric(
                    "pe_ratio",
                    f"P/E (last close / FY{year} diluted EPS)",
                    closes[-1] / eps.value,
                    "x",
                    formula,
                    "valuation",
                    f"FY{year}",
                    evidence_ids=sorted({prices.evidence_id, eps.evidence_id}),
                )
            )
    return out

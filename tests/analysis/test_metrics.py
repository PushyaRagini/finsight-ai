"""Metric tests. Expected values are worked out by hand from the inputs in each test."""

import math
from datetime import date, timedelta

import pytest

from finsight.analysis import FactsTable, analyze
from finsight.analysis.metrics import _Input, cagr, growth, market_metrics, ratio
from finsight.demo import load_demo_dataset
from finsight.models import FinancialFact, PricePoint, PriceSeries, SourceType, make_evidence_id

EV_A = make_evidence_id(SourceType.XBRL_FACT, "a")
EV_B = make_evidence_id(SourceType.XBRL_FACT, "b")
EV_P = make_evidence_id(SourceType.MARKET_DATA, "p")


def fact(
    concept: str, year: int, value: float, ev: str = EV_A, fp: str = "FY", end: date | None = None
) -> FinancialFact:
    end = end or date(year, 12, 31)
    instant = concept in {
        "Assets",
        "Liabilities",
        "StockholdersEquity",
        "LongTermDebt",
        "CashAndCashEquivalentsAtCarryingValue",
    }
    return FinancialFact(
        concept=concept,
        label=concept,
        value=value,
        unit="USD",
        period_start=None if instant else end - timedelta(days=364 if fp == "FY" else 90),
        period_end=end,
        fiscal_year=year,
        fiscal_period=fp,
        form_type="10-K" if fp == "FY" else "10-Q",
        evidence_id=ev,
    )


# --- primitive calculations ----------------------------------------------------------------
def test_ratio_basic_and_audit_trail() -> None:
    m = ratio(
        "m",
        "m",
        _Input("a", 30.0, (EV_A,)),
        _Input("b", 120.0, (EV_B,)),
        category="profitability",
        period="FY2025",
    )
    assert m.value == 0.25 and m.formula == "a / b"
    assert m.input_evidence_ids == sorted([EV_A, EV_B])


@pytest.mark.parametrize("den", [0.0, -5.0])
def test_ratio_with_zero_or_negative_denominator_is_none(den: float) -> None:
    m = ratio(
        "m",
        "m",
        _Input("a", 1.0, (EV_A,)),
        _Input("b", den, (EV_B,)),
        category="leverage",
        period="FY2025",
    )
    assert m.value is None and "not meaningful" in (m.note or "")
    assert m.input_evidence_ids == []


def test_missing_input_is_reported_not_filled() -> None:
    m = ratio(
        "m",
        "m",
        _Input("Gross profit", None),
        _Input("b", 2.0, (EV_B,)),
        category="profitability",
        period="FY2025",
    )
    assert m.value is None and m.note == "missing input: Gross profit"


def test_growth_and_negative_base() -> None:
    up = growth(
        "g",
        "g",
        _Input("now", 115.0, (EV_A,)),
        _Input("then", 100.0, (EV_B,)),
        category="growth",
        period="FY2025",
    )
    assert up.value == pytest.approx(0.15)
    neg = growth(
        "g",
        "g",
        _Input("now", 10.0, (EV_A,)),
        _Input("then", -20.0, (EV_B,)),
        category="growth",
        period="FY2025",
    )
    assert neg.value is None and "non-positive" in (neg.note or "")


def test_cagr() -> None:
    m = cagr(
        "c",
        "c",
        _Input("end", 121.0, (EV_A,)),
        _Input("start", 100.0, (EV_B,)),
        2,
        period="FY2023-FY2025",
    )
    assert m.value == pytest.approx(0.10)
    bad = cagr(
        "c", "c", _Input("end", 121.0, (EV_A,)), _Input("start", 0.0, (EV_B,)), 2, period="x"
    )
    assert bad.value is None


# --- demo company: values checked by hand -------------------------------------------------
@pytest.fixture(scope="module")
def demo_result():  # type: ignore[no-untyped-def]
    ds = load_demo_dataset()
    return analyze("DEMO", ds.facts, ds.prices)


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("revenue_growth_fy2025", 1545.6 / 1380 - 1),  # 12.0%
        ("revenue_growth_fy2024", 1380 / 1200 - 1),  # 15.0%
        ("gross_margin_fy2025", 927.36 / 1545.6),  # 60.0%
        ("operating_margin_fy2025", 216.38 / 1545.6),
        ("net_margin_fy2025", 160 / 1545.6),
        ("free_cash_flow_fy2025", (262 - 95) * 1e6),
        ("fcf_conversion_fy2025", (262 - 95) / 160),
        ("return_on_equity_fy2025", 160 / 1390),
        ("debt_to_equity_fy2025", 450 / 1390),
        ("liabilities_to_assets_fy2025", 1090 / 2480),
        ("cash_to_debt_fy2025", 340 / 450),
        ("eps_growth_fy2025", 1.57 / 1.54 - 1),
        ("revenue_cagr_2y_fy2025", (1545.6 / 1200) ** 0.5 - 1),
        ("revenue_growth_latest_quarter_yoy", 410 / 372 - 1),
    ],
)
def test_demo_metric_values(demo_result, name: str, expected: float) -> None:  # type: ignore[no-untyped-def]
    assert demo_result.value(name) == pytest.approx(expected, rel=1e-9)


def test_demo_first_year_growth_is_missing_not_invented(demo_result) -> None:  # type: ignore[no-untyped-def]
    m = demo_result.metric("revenue_growth_fy2023")
    assert m.value is None and "FY2022" in m.note


def test_every_computed_metric_cites_real_evidence(demo_result) -> None:  # type: ignore[no-untyped-def]
    ids = {e.evidence_id for e in load_demo_dataset().evidence}
    for m in demo_result.metrics:
        if m.value is not None:
            assert m.input_evidence_ids and set(m.input_evidence_ids) <= ids, m.name


def test_derived_metric_keeps_evidence_of_all_inputs() -> None:
    facts = [
        fact("Revenues", 2025, 1000, EV_A),
        fact("NetCashProvidedByUsedInOperatingActivities", 2025, 300, EV_A),
        fact("PaymentsToAcquirePropertyPlantAndEquipment", 2025, 100, EV_B),
    ]
    result = analyze("TEST", facts)
    m = result.metric("fcf_margin_fy2025")
    assert m is not None and m.value == pytest.approx(0.2)
    assert m.input_evidence_ids == sorted([EV_A, EV_B])


def test_metric_names_are_unique(demo_result) -> None:  # type: ignore[no-untyped-def]
    names = [m.name for m in demo_result.metrics]
    assert len(names) == len(set(names))


# --- market metrics ------------------------------------------------------------------------
def series(closes: list[float]) -> PriceSeries:
    start = date(2026, 1, 1)
    return PriceSeries(
        ticker="TEST",
        evidence_id=EV_P,
        points=[
            PricePoint(day=start + timedelta(days=i), open=c, high=c, low=c, close=c, volume=1)
            for i, c in enumerate(closes)
        ],
    )


def test_drawdown_return_and_range() -> None:
    m = {x.name: x for x in market_metrics(series([100, 120, 90, 110]))}
    assert m["max_drawdown"].value == pytest.approx(90 / 120 - 1)  # -25%
    assert m["price_return_period"].value == pytest.approx(0.10)
    assert m["high_52w"].value == 120 and m["low_52w"].value == 90
    assert m["price_vs_period_high"].value == pytest.approx(110 / 120 - 1)
    assert m["volatility_annualized"].value is None  # fewer than 20 points
    assert all(x.input_evidence_ids in ([EV_P], []) for x in m.values())


def test_volatility_of_alternating_returns() -> None:
    # alternate +r and -r log returns: sample stdev is known in closed form
    r = 0.01
    closes = [100.0]
    for i in range(40):
        closes.append(closes[-1] * math.exp(r if i % 2 == 0 else -r))
    vol = {x.name: x for x in market_metrics(series(closes))}["volatility_annualized"].value
    n = 40
    expected = math.sqrt(n * r * r / (n - 1)) * math.sqrt(252)
    assert vol == pytest.approx(expected)


def test_pe_ratio_and_negative_eps() -> None:
    eps_pos = [fact("Revenues", 2025, 1), fact("EarningsPerShareDiluted", 2025, 2.5, EV_B)]
    pe = {x.name: x for x in market_metrics(series([50.0]), FactsTable(eps_pos))}["pe_ratio"]
    assert pe.value == 20 and pe.input_evidence_ids == sorted([EV_P, EV_B])
    eps_neg = [fact("Revenues", 2025, 1), fact("EarningsPerShareDiluted", 2025, -1.0)]
    pe_neg = {x.name: x for x in market_metrics(series([50.0]), FactsTable(eps_neg))}["pe_ratio"]
    assert pe_neg.value is None and "not meaningful" in (pe_neg.note or "")


def test_analyze_without_prices_or_facts() -> None:
    no_prices = analyze("TEST", [fact("Revenues", 2025, 10)])
    assert any("Price history was unavailable" in n for n in no_prices.notes)
    empty = analyze("TEST", [])
    assert empty.metrics == [] and any("No annual financial facts" in n for n in empty.notes)


def test_facts_table_prefers_latest_period_end_and_finds_prior_quarter() -> None:
    q = fact("Revenues", 2026, 270, fp="Q3", end=date(2026, 9, 30))
    q_prior = fact("Revenues", 2025, 250, fp="Q3", end=date(2025, 9, 30))
    table = FactsTable([q, q_prior, fact("Revenues", 2025, 1000)])
    assert table.latest_quarter() == q
    assert table.same_quarter_prior_year(q) == q_prior
    assert table.latest_fiscal_year() == 2025 and table.fiscal_years() == [2025]

from finsight.analysis import analyze
from finsight.demo import load_demo_dataset
from finsight.models import RiskSeverity
from tests.analysis.test_metrics import fact, series


def codes(result) -> set[str]:  # type: ignore[no-untyped-def]
    return {f.code for f in result.risk_flags}


def test_healthy_demo_company_triggers_no_fundamental_flags() -> None:
    ds = load_demo_dataset()
    assert codes(analyze("DEMO", ds.facts, ds.prices)) == set()


def test_distressed_company_flags() -> None:
    facts = [
        fact("Revenues", 2024, 1000),
        fact("Revenues", 2025, 850),  # -15%
        fact("GrossProfit", 2024, 500),
        fact("GrossProfit", 2025, 380),  # 50% -> 44.7%
        fact("NetIncomeLoss", 2024, 50),
        fact("NetIncomeLoss", 2025, -40),
        fact("NetCashProvidedByUsedInOperatingActivities", 2025, 20),
        fact("PaymentsToAcquirePropertyPlantAndEquipment", 2025, 60),
        fact("LongTermDebt", 2025, 900),
        fact("StockholdersEquity", 2025, 200),  # 4.5x
        fact("CashAndCashEquivalentsAtCarryingValue", 2025, 100),  # 0.11x
    ]
    closes = [100.0, 60.0] * 15  # violent swings, -40% drawdown
    result = analyze("BAD", facts, series(closes))
    assert codes(result) >= {
        "net_loss",
        "revenue_decline_severe",
        "earnings_decline",
        "negative_free_cash_flow",
        "high_leverage_severe",
        "low_cash_coverage",
        "gross_margin_compression",
        "high_volatility",
        "deep_drawdown",
    }
    assert "revenue_decline" not in codes(result)  # severe and mild are exclusive
    by = {f.code: f for f in result.risk_flags}
    assert by["net_loss"].severity is RiskSeverity.HIGH
    assert by["gross_margin_compression"].metric_names == [
        "gross_margin_fy2025",
        "gross_margin_fy2024",
    ]
    assert "5.3 percentage points" in by["gross_margin_compression"].description
    # every flag points at metrics that exist and were computed
    for flag in result.risk_flags:
        assert all(result.value(n) is not None for n in flag.metric_names)


def test_mild_decline_and_moderate_leverage() -> None:
    facts = [
        fact("Revenues", 2024, 1000),
        fact("Revenues", 2025, 950),
        fact("LongTermDebt", 2025, 300),
        fact("StockholdersEquity", 2025, 100),
    ]
    result = analyze("MID", facts)
    assert {"revenue_decline", "high_leverage"} <= codes(result)
    assert "high_leverage_severe" not in codes(result)

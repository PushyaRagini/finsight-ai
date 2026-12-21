"""Rule-based risk flags.

Each rule is a simple threshold on a computed metric, written down in ``rule`` so a reader
can see exactly why a flag fired. Thresholds are deliberately conservative screening
heuristics, not judgements; the memo writer presents them as such.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from finsight.models import AnalysisResult, RiskFlag, RiskSeverity


@dataclass(frozen=True)
class RiskRule:
    code: str
    metric: str  # metric name template, {fy} is replaced with the latest fiscal year
    test: Callable[[float], bool]
    rule: str
    severity: RiskSeverity
    description: str


RULES: tuple[RiskRule, ...] = (
    RiskRule(
        "net_loss",
        "net_margin_fy{fy}",
        lambda v: v < 0,
        "net_margin < 0",
        RiskSeverity.HIGH,
        "The company reported a net loss in FY{fy}.",
    ),
    RiskRule(
        "revenue_decline_severe",
        "revenue_growth_fy{fy}",
        lambda v: v < -0.10,
        "revenue_growth < -10%",
        RiskSeverity.HIGH,
        "Revenue fell more than 10% in FY{fy}.",
    ),
    RiskRule(
        "revenue_decline",
        "revenue_growth_fy{fy}",
        lambda v: -0.10 <= v < 0,
        "-10% <= revenue_growth < 0",
        RiskSeverity.MEDIUM,
        "Revenue declined in FY{fy}.",
    ),
    RiskRule(
        "earnings_decline",
        "net_income_growth_fy{fy}",
        lambda v: v < -0.10,
        "net_income_growth < -10%",
        RiskSeverity.MEDIUM,
        "Net income fell more than 10% in FY{fy}.",
    ),
    RiskRule(
        "negative_free_cash_flow",
        "free_cash_flow_fy{fy}",
        lambda v: v < 0,
        "free_cash_flow < 0",
        RiskSeverity.MEDIUM,
        "Operating cash flow did not cover capital spending in FY{fy}.",
    ),
    RiskRule(
        "weak_cash_conversion",
        "fcf_conversion_fy{fy}",
        lambda v: v < 0.5,
        "free_cash_flow / net_income < 0.5",
        RiskSeverity.LOW,
        "Less than half of FY{fy} net income turned into free cash flow.",
    ),
    RiskRule(
        "high_leverage_severe",
        "debt_to_equity_fy{fy}",
        lambda v: v > 4,
        "long_term_debt / equity > 4",
        RiskSeverity.HIGH,
        "Long-term debt is more than four times equity (FY{fy}).",
    ),
    RiskRule(
        "high_leverage",
        "debt_to_equity_fy{fy}",
        lambda v: 2 < v <= 4,
        "2 < long_term_debt / equity <= 4",
        RiskSeverity.MEDIUM,
        "Long-term debt is more than twice equity (FY{fy}).",
    ),
    RiskRule(
        "low_cash_coverage",
        "cash_to_debt_fy{fy}",
        lambda v: v < 0.25,
        "cash / long_term_debt < 0.25",
        RiskSeverity.LOW,
        "Cash covers less than a quarter of long-term debt (FY{fy}).",
    ),
    RiskRule(
        "high_volatility",
        "volatility_annualized",
        lambda v: v > 0.5,
        "annualised volatility > 50%",
        RiskSeverity.MEDIUM,
        "The share price has been highly volatile.",
    ),
    RiskRule(
        "deep_drawdown",
        "max_drawdown",
        lambda v: v < -0.30,
        "max_drawdown < -30%",
        RiskSeverity.MEDIUM,
        "The share price fell more than 30% from a peak during the period.",
    ),
)

MARGIN_COMPRESSION_PP = 0.02


def evaluate_risks(result: AnalysisResult, latest_fy: int | None) -> list[RiskFlag]:
    flags: list[RiskFlag] = []
    for rule in RULES:
        if "{fy}" in rule.metric and latest_fy is None:
            continue
        name = rule.metric.format(fy=latest_fy)
        value = result.value(name)
        if value is not None and rule.test(value):
            flags.append(
                RiskFlag(
                    code=rule.code,
                    severity=rule.severity,
                    rule=rule.rule,
                    metric_names=[name],
                    description=rule.description.format(fy=latest_fy),
                )
            )

    if latest_fy is not None:
        for kind in ("gross", "operating"):
            prior_fy = latest_fy - 1
            cur_name, prev_name = f"{kind}_margin_fy{latest_fy}", f"{kind}_margin_fy{prior_fy}"
            cur, prev = result.value(cur_name), result.value(prev_name)
            if cur is not None and prev is not None and cur - prev < -MARGIN_COMPRESSION_PP:
                flags.append(
                    RiskFlag(
                        code=f"{kind}_margin_compression",
                        severity=RiskSeverity.MEDIUM,
                        rule=f"{kind}_margin FY{latest_fy} - FY{prior_fy} < -2 percentage points",
                        metric_names=[cur_name, prev_name],
                        description=f"{kind.capitalize()} margin fell by "
                        f"{(prev - cur) * 100:.1f} percentage points in FY{latest_fy}.",
                    )
                )
    return flags

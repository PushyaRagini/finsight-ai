"""Numbers: reported facts, price history and deterministic calculations.

Facts are what a company reported (each tied to an ``evidence_id``). Calculations are
what *our code* derived from facts, and they record their formula and inputs so that
anyone can recompute them. The LLM never invents either.
"""

from __future__ import annotations

from datetime import date
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator

from finsight.models.evidence import EVIDENCE_ID_PATTERN


class FinancialFact(BaseModel):
    """A single reported value, e.g. FY2025 revenue, from an XBRL filing."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    concept: str = Field(description="XBRL concept, e.g. 'Revenues'", min_length=1)
    label: str = Field(min_length=1)
    value: float
    unit: str = Field(description="e.g. USD, shares, USD/shares")
    period_start: date | None = Field(default=None, description="None for point-in-time items")
    period_end: date
    fiscal_year: int = Field(ge=1990, le=2100)
    fiscal_period: str = Field(pattern=r"^(FY|Q[1-4])$")
    form_type: str
    evidence_id: str = Field(pattern=EVIDENCE_ID_PATTERN)

    @model_validator(mode="after")
    def _check_period(self) -> FinancialFact:
        if self.period_start and self.period_start > self.period_end:
            raise ValueError("period_start is after period_end")
        return self


class PricePoint(BaseModel):
    """One daily (or weekly) bar of market data."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    day: date
    open: float = Field(gt=0)
    high: float = Field(gt=0)
    low: float = Field(gt=0)
    close: float = Field(gt=0)
    volume: int = Field(ge=0)

    @model_validator(mode="after")
    def _check_range(self) -> PricePoint:
        if not (self.low <= min(self.open, self.close) <= max(self.open, self.close) <= self.high):
            raise ValueError("price bar is inconsistent (low/open/close/high)")
        return self


class PriceSeries(BaseModel):
    """A price history for one ticker, tied to the evidence record it came from."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    ticker: str
    currency: str = "USD"
    points: list[PricePoint] = Field(min_length=1)
    evidence_id: str = Field(pattern=EVIDENCE_ID_PATTERN)

    @model_validator(mode="after")
    def _check_sorted(self) -> PriceSeries:
        days = [p.day for p in self.points]
        if days != sorted(days) or len(set(days)) != len(days):
            raise ValueError("price points must be sorted by day with no duplicates")
        return self


class CalculatedMetric(BaseModel):
    """A number computed by deterministic Python code, with an audit trail."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(description="e.g. 'gross_margin_fy2025'", min_length=1)
    label: str
    value: float | None = Field(description="None when inputs were missing or invalid")
    unit: str = Field(description="e.g. ratio, percent, USD, x")
    formula: str = Field(description="e.g. 'GrossProfit / Revenues'")
    category: str = Field(
        default="other",
        description="growth | profitability | cash_flow | leverage | market | valuation",
    )
    period: str | None = Field(default=None, description="e.g. FY2025, Q3 2026, or trailing 1y")
    input_evidence_ids: list[str] = Field(default_factory=list)
    note: str | None = Field(default=None, description="Why value is None, or caveats")

    @model_validator(mode="after")
    def _check_audit_trail(self) -> CalculatedMetric:
        if self.value is not None and not self.input_evidence_ids:
            raise ValueError("a computed value must list the evidence it was computed from")
        if self.value is None and not self.note:
            raise ValueError("explain in `note` why the metric could not be computed")
        return self


class RiskSeverity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class RiskFlag(BaseModel):
    """A rule-based warning computed from metrics (never from LLM judgement)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    code: str = Field(min_length=1)
    severity: RiskSeverity
    description: str
    rule: str = Field(description="The deterministic rule that fired, e.g. 'net_margin < 0'")
    metric_names: list[str] = Field(min_length=1)


class AnalysisResult(BaseModel):
    """Everything the Financial Analysis agent produces."""

    model_config = ConfigDict(extra="forbid")

    ticker: str
    metrics: list[CalculatedMetric] = Field(default_factory=list)
    risk_flags: list[RiskFlag] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)

    def metric(self, name: str) -> CalculatedMetric | None:
        return next((m for m in self.metrics if m.name == name), None)

    def value(self, name: str) -> float | None:
        m = self.metric(name)
        return m.value if m else None

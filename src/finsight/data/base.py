"""Interfaces (Protocols) that live and demo data sources both implement.

Agents depend only on these, so switching between real APIs and demo fixtures is a
one-line change in ``factory.py`` and agents never know the difference.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Protocol

from finsight.models import Company, Evidence, FinancialFact, PriceSeries

FILING_FORMS: tuple[str, ...] = ("10-K", "10-Q", "8-K")


@dataclass(frozen=True)
class FactsBundle:
    facts: list[FinancialFact]
    evidence: list[Evidence]


@dataclass(frozen=True)
class PriceBundle:
    series: PriceSeries
    evidence: Evidence


@dataclass(frozen=True)
class CommentaryResult:
    """Management commentary (transcript passages or earnings-release text)."""

    available: bool
    evidence: list[Evidence] = field(default_factory=list)
    reason: str | None = None  # why it is unavailable, shown to the user


class SecDataSource(Protocol):
    def lookup_company(self, ticker: str) -> Company: ...

    def recent_filings(
        self, company: Company, forms: tuple[str, ...] = FILING_FORMS, limit: int = 10
    ) -> list[Evidence]: ...

    def financial_facts(self, company: Company) -> FactsBundle: ...


class MarketDataSource(Protocol):
    def daily_prices(self, ticker: str, start: date, end: date) -> PriceBundle: ...


class CommentarySource(Protocol):
    def management_commentary(self, company: Company) -> CommentaryResult: ...

"""Fast lookups over reported facts, keyed by concept and period."""

from __future__ import annotations

from collections.abc import Iterable

from finsight.models import FinancialFact


class FactsTable:
    def __init__(self, facts: Iterable[FinancialFact]) -> None:
        self._annual: dict[tuple[str, int], FinancialFact] = {}
        self._quarterly: dict[tuple[str, int, str], FinancialFact] = {}
        for fact in facts:
            if fact.fiscal_period == "FY":
                self._keep_latest(self._annual, (fact.concept, fact.fiscal_year), fact)
            else:
                key = (fact.concept, fact.period_end.year, fact.fiscal_period)
                self._keep_latest(self._quarterly, key, fact)

    @staticmethod
    def _keep_latest(store: dict, key: tuple, fact: FinancialFact) -> None:  # type: ignore[type-arg]
        current = store.get(key)
        if current is None or fact.period_end > current.period_end:
            store[key] = fact

    def annual(self, concept: str, fiscal_year: int) -> FinancialFact | None:
        return self._annual.get((concept, fiscal_year))

    def fiscal_years(self, concept: str = "Revenues") -> list[int]:
        return sorted(year for (c, year) in self._annual if c == concept)

    def latest_fiscal_year(self) -> int | None:
        years = self.fiscal_years("Revenues") or sorted({y for (_, y) in self._annual})
        return years[-1] if years else None

    def latest_quarter(self, concept: str = "Revenues") -> FinancialFact | None:
        candidates = [f for (c, _, _), f in self._quarterly.items() if c == concept]
        return max(candidates, key=lambda f: f.period_end) if candidates else None

    def same_quarter_prior_year(self, fact: FinancialFact) -> FinancialFact | None:
        """The matching quarter one year earlier (same fiscal quarter label)."""
        candidates = [
            f
            for (c, _, fp), f in self._quarterly.items()
            if c == fact.concept
            and fp == fact.fiscal_period
            and 350 <= (fact.period_end - f.period_end).days <= 380
        ]
        return candidates[0] if candidates else None

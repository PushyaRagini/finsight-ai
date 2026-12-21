"""Demo-mode data sources backed by the synthetic fixture (no network, no keys).

They implement exactly the same interfaces as the live clients, so the rest of the
app runs unchanged in demo mode.
"""

from __future__ import annotations

from datetime import date

from finsight.data.base import FILING_FORMS, CommentaryResult, FactsBundle, PriceBundle
from finsight.data.errors import DataUnavailableError
from finsight.demo import DemoDataset, load_demo_dataset
from finsight.models import Company, Evidence, PriceSeries, SourceType


def _check_ticker(ds: DemoDataset, ticker: str) -> None:
    if ticker.strip().upper() != ds.company.ticker:
        raise DataUnavailableError(
            "demo",
            f"demo mode only contains the fictional ticker {ds.company.ticker}; "
            f"turn off demo mode to research {ticker.upper()}",
        )


class DemoSecSource:
    def __init__(self, dataset: DemoDataset | None = None) -> None:
        self.ds = dataset or load_demo_dataset()

    def lookup_company(self, ticker: str) -> Company:
        _check_ticker(self.ds, ticker)
        p = self.ds.company
        return Company(
            ticker=p.ticker,
            name=p.name,
            cik=p.cik,
            sic_description=p.sector,
            fiscal_year_end=p.fiscal_year_end.replace("-", ""),
            is_demo=True,
        )

    def recent_filings(
        self, company: Company, forms: tuple[str, ...] = FILING_FORMS, limit: int = 10
    ) -> list[Evidence]:
        _check_ticker(self.ds, company.ticker)
        filings = [
            e
            for e in self.ds.evidence
            if e.source_type is SourceType.SEC_FILING and e.form_type in forms
        ]
        filings.sort(key=lambda e: e.filing_date or date.min, reverse=True)
        return filings[:limit]

    def financial_facts(self, company: Company) -> FactsBundle:
        _check_ticker(self.ds, company.ticker)
        used = {f.evidence_id for f in self.ds.facts}
        return FactsBundle(
            facts=list(self.ds.facts),
            evidence=[e for e in self.ds.evidence if e.evidence_id in used],
        )


class DemoMarketSource:
    def __init__(self, dataset: DemoDataset | None = None) -> None:
        self.ds = dataset or load_demo_dataset()

    def daily_prices(self, ticker: str, start: date, end: date) -> PriceBundle:
        _check_ticker(self.ds, ticker)
        points = [p for p in self.ds.prices.points if start <= p.day <= end]
        if not points:
            raise DataUnavailableError("demo", "no demo prices in the requested range")
        series = PriceSeries(
            ticker=self.ds.prices.ticker, points=points, evidence_id=self.ds.prices.evidence_id
        )
        evidence = next(e for e in self.ds.evidence if e.evidence_id == series.evidence_id)
        return PriceBundle(series=series, evidence=evidence)


class DemoCommentarySource:
    """Returns the demo transcript. ``available=False`` simulates a missing transcript."""

    def __init__(self, dataset: DemoDataset | None = None, *, available: bool = True) -> None:
        self.ds = dataset or load_demo_dataset()
        self.available = available and self.ds.transcript_available

    def management_commentary(self, company: Company) -> CommentaryResult:
        _check_ticker(self.ds, company.ticker)
        if not self.available:
            return CommentaryResult(
                available=False, reason="demo: transcript deliberately marked unavailable"
            )
        kinds = {SourceType.EARNINGS_TRANSCRIPT, SourceType.EARNINGS_RELEASE}
        return CommentaryResult(
            available=True, evidence=[e for e in self.ds.evidence if e.source_type in kinds]
        )

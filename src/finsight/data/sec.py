"""SEC EDGAR client: company lookup, recent filings and XBRL financial facts.

Uses only the free, official endpoints documented at
https://www.sec.gov/search-filings/edgar-application-programming-interfaces :

* ``https://www.sec.gov/files/company_tickers.json``        ticker -> CIK
* ``https://data.sec.gov/submissions/CIK##########.json``  filing history
* ``https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json``  XBRL facts

The SEC requires a descriptive User-Agent with contact details and allows at most
10 requests/second (https://www.sec.gov/os/accessing-edgar-data).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from finsight.data.base import FILING_FORMS, FactsBundle
from finsight.data.errors import DataUnavailableError, UpstreamError
from finsight.data.http import HttpClient
from finsight.logging_config import get_logger
from finsight.models import Company, Evidence, FinancialFact, SourceType, make_evidence_id

log = get_logger("data.sec")

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
COMPANYFACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
ARCHIVES_BASE = "https://www.sec.gov/Archives/edgar/data"
PUBLISHER = "U.S. SEC EDGAR"


@dataclass(frozen=True)
class ConceptSpec:
    """A canonical metric and the us-gaap tags companies use for it, in priority order."""

    canonical: str
    label: str
    tags: tuple[str, ...]
    unit: str = "USD"
    instant: bool = False  # balance-sheet items are a point in time, not a period


CONCEPTS: tuple[ConceptSpec, ...] = (
    ConceptSpec(
        "Revenues",
        "Revenue",
        (
            "Revenues",
            "RevenueFromContractWithCustomerExcludingAssessedTax",
            "RevenueFromContractWithCustomerIncludingAssessedTax",
            "RevenuesNetOfInterestExpense",
            "SalesRevenueNet",
        ),
    ),
    ConceptSpec("GrossProfit", "Gross profit", ("GrossProfit",)),
    ConceptSpec("OperatingIncomeLoss", "Operating income", ("OperatingIncomeLoss",)),
    ConceptSpec("NetIncomeLoss", "Net income", ("NetIncomeLoss",)),
    ConceptSpec(
        "NetCashProvidedByUsedInOperatingActivities",
        "Cash from operations",
        ("NetCashProvidedByUsedInOperatingActivities",),
    ),
    ConceptSpec(
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "Capital expenditures",
        ("PaymentsToAcquirePropertyPlantAndEquipment",),
    ),
    ConceptSpec(
        "CashAndCashEquivalentsAtCarryingValue",
        "Cash and equivalents",
        ("CashAndCashEquivalentsAtCarryingValue",),
        instant=True,
    ),
    ConceptSpec("Assets", "Total assets", ("Assets",), instant=True),
    ConceptSpec("Liabilities", "Total liabilities", ("Liabilities",), instant=True),
    ConceptSpec(
        "StockholdersEquity", "Stockholders' equity", ("StockholdersEquity",), instant=True
    ),
    ConceptSpec(
        "LongTermDebt", "Long-term debt", ("LongTermDebt", "LongTermDebtNoncurrent"), instant=True
    ),
    ConceptSpec(
        "WeightedAverageNumberOfDilutedSharesOutstanding",
        "Diluted shares",
        ("WeightedAverageNumberOfDilutedSharesOutstanding",),
        unit="shares",
    ),
    ConceptSpec(
        "EarningsPerShareDiluted", "Diluted EPS", ("EarningsPerShareDiluted",), unit="USD/shares"
    ),
)

ANNUAL_DAYS = range(350, 380)  # a fiscal year is 52-53 weeks
QUARTER_DAYS = range(84, 98)  # a fiscal quarter is 13-14 weeks


def pad_cik(cik: int | str) -> str:
    return str(int(cik)).zfill(10)


def filing_index_url(cik: int, accession: str) -> str:
    return f"{ARCHIVES_BASE}/{cik}/{accession.replace('-', '')}/{accession}-index.html"


def filing_document_url(cik: int, accession: str, document: str) -> str:
    return f"{ARCHIVES_BASE}/{cik}/{accession.replace('-', '')}/{document}"


def _parse_date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


class SecEdgarClient:
    """Live SEC EDGAR data source. Implements ``SecDataSource``."""

    def __init__(self, http: HttpClient, *, max_fiscal_years: int = 5, max_quarters: int = 8):
        self.http = http
        self.max_fiscal_years = max_fiscal_years
        self.max_quarters = max_quarters
        self._ticker_map: dict[str, tuple[int, str]] | None = None

    # -- Company lookup ---------------------------------------------------------------
    def _load_tickers(self) -> dict[str, tuple[int, str]]:
        if self._ticker_map is None:
            raw = self.http.get_json(TICKERS_URL)
            try:
                self._ticker_map = {
                    row["ticker"].upper(): (int(row["cik_str"]), row["title"])
                    for row in raw.values()
                }
            except (AttributeError, KeyError, TypeError) as exc:
                raise UpstreamError("sec", "unexpected company_tickers.json format") from exc
        return self._ticker_map

    def lookup_company(self, ticker: str) -> Company:
        ticker = ticker.strip().upper().replace(".", "-")  # SEC writes class shares as BRK-B
        entry = self._load_tickers().get(ticker)
        if entry is None:
            raise DataUnavailableError("sec", f"ticker {ticker!r} is not in the SEC ticker list")
        cik, _title = entry
        sub = self._submissions(cik)
        return Company(
            ticker=ticker,
            name=sub.get("name") or _title,
            cik=pad_cik(cik),
            sic_description=sub.get("sicDescription") or None,
            fiscal_year_end=sub.get("fiscalYearEnd") or None,
            exchanges=list(dict.fromkeys(e for e in sub.get("exchanges") or [] if e)),
        )

    def _submissions(self, cik: int) -> dict[str, Any]:
        data = self.http.get_json(SUBMISSIONS_URL.format(cik=pad_cik(cik)))
        if not isinstance(data, dict):
            raise UpstreamError("sec", "unexpected submissions format")
        return data

    # -- Filings ----------------------------------------------------------------------
    def recent_filings(
        self, company: Company, forms: tuple[str, ...] = FILING_FORMS, limit: int = 10
    ) -> list[Evidence]:
        recent = self._submissions(company.cik_int).get("filings", {}).get("recent", {})
        try:
            rows = list(
                zip(
                    recent["form"],
                    recent["accessionNumber"],
                    recent["filingDate"],
                    recent["reportDate"],
                    recent["primaryDocument"],
                    recent["items"],
                    strict=True,
                )
            )
        except (KeyError, ValueError) as exc:
            raise UpstreamError("sec", "unexpected filings format") from exc

        out: list[Evidence] = []
        for form, accession, filed, report_date, document, items in rows:
            if form not in forms:
                continue
            title = f"{company.name} {form}"
            if form == "8-K" and items:
                title += f" (items {items})"
            out.append(
                Evidence(
                    evidence_id=make_evidence_id(SourceType.SEC_FILING, accession),
                    source_type=SourceType.SEC_FILING,
                    ticker=company.ticker,
                    title=title,
                    source_url=filing_document_url(company.cik_int, accession, document),
                    publisher=PUBLISHER,
                    form_type=form,
                    filing_date=_parse_date(filed),
                    period_end=_parse_date(report_date),
                    accession_number=accession,
                    excerpt=f"8-K items: {items}" if form == "8-K" and items else None,
                )
            )
            if len(out) >= limit:
                break
        if not out:
            raise DataUnavailableError("sec", f"no {'/'.join(forms)} filings for {company.ticker}")
        return out

    # -- XBRL facts -------------------------------------------------------------------
    def financial_facts(self, company: Company) -> FactsBundle:
        data = self.http.get_json(COMPANYFACTS_URL.format(cik=company.cik))
        us_gaap = (data.get("facts") or {}).get("us-gaap") if isinstance(data, dict) else None
        if not us_gaap:
            raise DataUnavailableError("sec", f"no us-gaap XBRL facts for {company.ticker}")

        facts: list[FinancialFact] = []
        evidence: dict[str, Evidence] = {}
        for spec in CONCEPTS:
            for row in self._select_rows(us_gaap, spec):
                ev = evidence.get(row["accn"]) or self._xbrl_evidence(company, row)
                evidence[row["accn"]] = ev
                facts.append(self._to_fact(spec, row, ev.evidence_id))
        if not facts:
            raise DataUnavailableError("sec", f"no usable financial facts for {company.ticker}")
        log.info(
            "parsed %d facts from %d filings",
            len(facts),
            len(evidence),
            extra={"ticker": company.ticker},
        )
        return FactsBundle(facts=facts, evidence=list(evidence.values()))

    def _select_rows(self, us_gaap: dict[str, Any], spec: ConceptSpec) -> list[dict[str, Any]]:
        """Pick one value per period: annual values from 10-Ks, quarterly from 10-Qs.

        When several tags or filings report the same period (e.g. a restatement), the
        higher-priority tag wins, and within a tag the most recently filed value wins.
        """
        best: dict[tuple[str, str | None, str], tuple[int, str, dict[str, Any]]] = {}
        for priority, tag in enumerate(spec.tags):
            rows = ((us_gaap.get(tag) or {}).get("units") or {}).get(spec.unit) or []
            for row in rows:
                kind = self._period_kind(row, spec)
                if kind is None:
                    continue
                key = (row["end"], None if spec.instant else row.get("start"), kind)
                filed = str(row.get("filed", ""))
                current = best.get(key)
                if (
                    current is None
                    or priority < current[0]
                    or (priority == current[0] and filed > current[1])
                ):
                    best[key] = (priority, filed, row)

        annual = sorted((v[2] for k, v in best.items() if k[2] == "FY"), key=lambda r: r["end"])
        annual = annual[-self.max_fiscal_years :]
        annual_ends = {r["end"] for r in annual}
        # ignore quarters from tags a company stopped using long ago
        cutoff = str(int(annual[-1]["end"][:4]) - 3) + annual[-1]["end"][4:] if annual else ""
        quarterly = sorted(
            (
                v[2]
                for k, v in best.items()
                # a 10-Q repeats last year-end's balance sheet; keep that only as annual
                if k[2] == "Q" and k[0] > cutoff and not (spec.instant and k[0] in annual_ends)
            ),
            key=lambda r: r["end"],
        )
        return annual + quarterly[-self.max_quarters :]

    @staticmethod
    def _period_kind(row: dict[str, Any], spec: ConceptSpec) -> str | None:
        form, fp = row.get("form"), row.get("fp")
        if "end" not in row or "val" not in row or "accn" not in row:
            return None
        if form == "10-Q" and fp not in {"Q1", "Q2", "Q3"}:
            return None
        if spec.instant:
            if form == "10-K" and fp == "FY":
                return "FY"
            return "Q" if form == "10-Q" else None
        start, end = _parse_date(row.get("start")), _parse_date(row["end"])
        if start is None or end is None:
            return None
        days = (end - start).days
        if form == "10-K" and days in ANNUAL_DAYS:
            return "FY"
        if form == "10-Q" and days in QUARTER_DAYS:
            return "Q"
        return None

    @staticmethod
    def _to_fact(spec: ConceptSpec, row: dict[str, Any], evidence_id: str) -> FinancialFact:
        end = date.fromisoformat(row["end"])
        is_annual = row.get("form") == "10-K"
        fp = "FY" if is_annual else str(row["fp"])
        return FinancialFact(
            concept=spec.canonical,
            label=spec.label,
            value=float(row["val"]),
            unit=spec.unit,
            period_start=None if spec.instant else _parse_date(row.get("start")),
            period_end=end,
            # Convention: the fiscal year is named after the calendar year it ends in.
            fiscal_year=end.year,
            fiscal_period=fp,
            form_type=str(row.get("form")),
            evidence_id=evidence_id,
        )

    @staticmethod
    def _xbrl_evidence(company: Company, row: dict[str, Any]) -> Evidence:
        accession = row["accn"]
        return Evidence(
            evidence_id=make_evidence_id(SourceType.XBRL_FACT, accession),
            source_type=SourceType.XBRL_FACT,
            ticker=company.ticker,
            title=f"XBRL financial data from {company.name} {row.get('form')} "
            f"(accession {accession})",
            source_url=filing_index_url(company.cik_int, accession),
            publisher=PUBLISHER,
            form_type=row.get("form"),
            filing_date=_parse_date(row.get("filed")),
            accession_number=accession,
            fiscal_period=_filing_period_label(row),
        )


def _filing_period_label(row: dict[str, Any]) -> str | None:
    """The period of the *filing* (not of each value in it), e.g. 'FY2026' or 'Q3 FY2026'."""
    fy, fp = row.get("fy"), row.get("fp")
    if not fy or not fp:
        return None
    return f"FY{fy}" if fp == "FY" else f"{fp} FY{fy}"

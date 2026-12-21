"""Market data: daily price history from Stooq (free).

Since early 2026 Stooq requires a free API key for CSV downloads. Get one on stooq.com
and set ``FINSIGHT_STOOQ_API_KEY``. Without a key, or if Stooq refuses the request, the
client raises ``DataUnavailableError`` and the memo states that prices were unavailable.

The key is sent as a query parameter but never appears in citations, cache keys or logs.
"""

from __future__ import annotations

import csv
import io
from datetime import date

from finsight.data.base import PriceBundle
from finsight.data.errors import DataUnavailableError, UpstreamError
from finsight.data.http import HttpClient
from finsight.models import Evidence, PricePoint, PriceSeries, SourceType, make_evidence_id

STOOQ_CSV_URL = "https://stooq.com/q/d/l/"
STOOQ_PAGE_URL = "https://stooq.com/q/d/?s={symbol}"
EXPECTED_HEADER = ["Date", "Open", "High", "Low", "Close", "Volume"]


def stooq_symbol(ticker: str) -> str:
    """Stooq names US listings like ``aapl.us``; class shares use a dash (``brk-b.us``)."""
    return f"{ticker.strip().lower().replace('.', '-')}.us"


def parse_stooq_csv(text: str) -> list[PricePoint]:
    """Parse Stooq's CSV. Raises ``DataUnavailableError`` for HTML or 'no data' replies."""
    stripped = text.lstrip()
    if not stripped or stripped.startswith("<") or stripped.lower().startswith("no data"):
        raise DataUnavailableError(
            "stooq",
            "Stooq returned no CSV data (missing/invalid API key, unknown symbol, "
            "or the request was blocked)",
        )
    reader = csv.reader(io.StringIO(stripped))
    header = next(reader, [])
    if header[: len(EXPECTED_HEADER)] != EXPECTED_HEADER:
        raise UpstreamError("stooq", f"unexpected CSV header: {header[:6]}")
    points: list[PricePoint] = []
    for row in reader:
        if not row:
            continue
        try:
            points.append(
                PricePoint(
                    day=date.fromisoformat(row[0]),
                    open=float(row[1]),
                    high=float(row[2]),
                    low=float(row[3]),
                    close=float(row[4]),
                    volume=int(float(row[5])) if len(row) > 5 and row[5] else 0,
                )
            )
        except (ValueError, IndexError) as exc:
            raise UpstreamError("stooq", f"bad CSV row: {row}") from exc
    if not points:
        raise DataUnavailableError("stooq", "no price rows in the requested range")
    return sorted(points, key=lambda p: p.day)


class StooqClient:
    """Live market data source. Implements ``MarketDataSource``."""

    def __init__(self, http: HttpClient, api_key: str | None) -> None:
        self.http = http
        self._api_key = api_key

    def daily_prices(self, ticker: str, start: date, end: date) -> PriceBundle:
        if not self._api_key:
            raise DataUnavailableError(
                "stooq", "no Stooq API key configured (set FINSIGHT_STOOQ_API_KEY)"
            )
        symbol = stooq_symbol(ticker)
        params = {
            "s": symbol,
            "i": "d",
            "d1": start.strftime("%Y%m%d"),
            "d2": end.strftime("%Y%m%d"),
        }
        public_url = f"{STOOQ_CSV_URL}?s={symbol}&i=d&d1={params['d1']}&d2={params['d2']}"
        text = self.http.get_text(
            STOOQ_CSV_URL, {**params, "apikey": self._api_key}, cache_key=public_url
        )
        points = parse_stooq_csv(text)
        evidence = Evidence(
            evidence_id=make_evidence_id(SourceType.MARKET_DATA, f"stooq|{public_url}"),
            source_type=SourceType.MARKET_DATA,
            ticker=ticker.upper(),
            title=f"{ticker.upper()} daily prices {points[0].day} to {points[-1].day}",
            source_url=STOOQ_PAGE_URL.format(symbol=symbol),
            publisher="Stooq",
            period_start=points[0].day,
            period_end=points[-1].day,
        )
        series = PriceSeries(ticker=ticker.upper(), points=points, evidence_id=evidence.evidence_id)
        return PriceBundle(series=series, evidence=evidence)

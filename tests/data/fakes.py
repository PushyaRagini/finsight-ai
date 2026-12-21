"""Small fake SEC payloads shaped like the real EDGAR JSON (values are invented)."""

from __future__ import annotations

from typing import Any

CIK = 1234567
TICKERS: dict[str, Any] = {
    "0": {"cik_str": CIK, "ticker": "FAKE", "title": "Fake Corp"},
    "1": {"cik_str": 7654321, "ticker": "BRK-B", "title": "Class B Corp"},
}

SUBMISSIONS: dict[str, Any] = {
    "cik": str(CIK),
    "name": "FAKE CORP",
    "sicDescription": "Services-Prepackaged Software",
    "fiscalYearEnd": "1231",
    "exchanges": ["Nasdaq", "Nasdaq"],
    "filings": {
        "recent": {
            "form": ["4", "8-K", "10-Q", "8-K", "10-K"],
            "accessionNumber": [
                "0001234567-26-000005",
                "0001234567-26-000004",
                "0001234567-26-000003",
                "0001234567-26-000002",
                "0001234567-26-000001",
            ],
            "filingDate": ["2026-12-01", "2026-11-02", "2026-11-01", "2026-08-01", "2026-02-20"],
            "reportDate": ["2026-11-30", "2026-11-02", "2026-09-30", "2026-08-01", "2025-12-31"],
            "primaryDocument": [
                "form4.xml",
                "fake-8k.htm",
                "fake-10q.htm",
                "fake-8k2.htm",
                "fake-10k.htm",
            ],
            "items": ["", "2.02,9.01", "", "5.02", ""],
        }
    },
}


def _row(
    start: str | None, end: str, val: float, accn: str, fy: int, fp: str, form: str, filed: str
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "end": end,
        "val": val,
        "accn": accn,
        "fy": fy,
        "fp": fp,
        "form": form,
        "filed": filed,
    }
    if start:
        row["start"] = start
    return row


K25, K24, Q3 = "0001234567-26-000001", "0001234567-25-000001", "0001234567-26-000003"
COMPANYFACTS: dict[str, Any] = {
    "cik": CIK,
    "entityName": "FAKE CORP",
    "facts": {
        "us-gaap": {
            # Older tag, superseded by the higher-priority "Revenues" for FY2025.
            "RevenueFromContractWithCustomerExcludingAssessedTax": {
                "units": {
                    "USD": [
                        _row(
                            "2024-01-01", "2024-12-31", 900.0, K24, 2024, "FY", "10-K", "2025-02-20"
                        ),
                        _row(
                            "2025-01-01", "2025-12-31", 999.0, K25, 2025, "FY", "10-K", "2026-02-20"
                        ),
                    ]
                }
            },
            "Revenues": {
                "units": {
                    "USD": [
                        _row(
                            "2025-01-01",
                            "2025-12-31",
                            1000.0,
                            K25,
                            2025,
                            "FY",
                            "10-K",
                            "2026-02-20",
                        ),
                        # cumulative nine-month value: must be ignored (not a quarter, not a year)
                        _row(
                            "2026-01-01", "2026-09-30", 780.0, Q3, 2026, "Q3", "10-Q", "2026-11-01"
                        ),
                        _row(
                            "2026-07-01", "2026-09-30", 270.0, Q3, 2026, "Q3", "10-Q", "2026-11-01"
                        ),
                        _row(
                            "2025-07-01", "2025-09-30", 250.0, Q3, 2026, "Q3", "10-Q", "2026-11-01"
                        ),
                    ]
                }
            },
            "NetIncomeLoss": {
                "units": {
                    "USD": [
                        # FY2024 as first reported, then restated in the FY2025 10-K: restated wins
                        _row(
                            "2024-01-01", "2024-12-31", 80.0, K24, 2024, "FY", "10-K", "2025-02-20"
                        ),
                        _row(
                            "2024-01-01", "2024-12-31", 85.0, K25, 2025, "FY", "10-K", "2026-02-20"
                        ),
                        _row(
                            "2025-01-01", "2025-12-31", 100.0, K25, 2025, "FY", "10-K", "2026-02-20"
                        ),
                    ]
                }
            },
            "Assets": {
                "units": {
                    "USD": [
                        _row(None, "2025-12-31", 5000.0, K25, 2025, "FY", "10-K", "2026-02-20"),
                        # year-end balance repeated in the 10-Q: should stay annual only
                        _row(None, "2025-12-31", 5000.0, Q3, 2026, "Q3", "10-Q", "2026-11-01"),
                        _row(None, "2026-09-30", 5300.0, Q3, 2026, "Q3", "10-Q", "2026-11-01"),
                    ]
                }
            },
            "EarningsPerShareDiluted": {
                "units": {
                    "USD/shares": [
                        _row(
                            "2025-01-01", "2025-12-31", 1.25, K25, 2025, "FY", "10-K", "2026-02-20"
                        ),
                    ]
                }
            },
        }
    },
}

EX991_HTML = """<DOCUMENT>
<TYPE>EX-99.1
<SEQUENCE>2
<FILENAME>fake-ex99_1.htm
<html><head><title>x</title><style>p{color:red}</style></head><body>
<p>Exhibit 99.1</p><p>Fake Corp reports third quarter results</p>
<div>Revenue was $270&nbsp;million.</div><script>alert(1)</script>
<p>"We are pleased," said the CEO.</p></body></html>"""

FILING_INDEX: dict[str, Any] = {
    "directory": {
        "item": [
            {"name": "0001234567-26-000004-index.html"},
            {"name": "fake-8k.htm"},
            {"name": "fake-ex99_2.htm"},
            {"name": "fake-ex99_1.htm"},
        ]
    }
}

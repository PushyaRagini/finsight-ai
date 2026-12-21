"""Evidence: the single source of truth that every claim in a memo must point back to.

Each retrieved item (a filing, an XBRL fact, a transcript passage, a price series) becomes
one ``Evidence`` record with a stable ``evidence_id``. Memos cite these ids, and the Critic
checks that every cited id exists and actually supports the claim.
"""

from __future__ import annotations

import hashlib
import re
from datetime import UTC, date, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

EVIDENCE_ID_PATTERN = r"^EV-[A-Z0-9]+-[0-9a-f]{10}$"
TICKER_PATTERN = r"^[A-Z][A-Z0-9.\-]{0,9}$"


class SourceType(StrEnum):
    """Where a piece of evidence came from."""

    SEC_FILING = "sec_filing"  # 10-K, 10-Q, 8-K documents
    XBRL_FACT = "xbrl_fact"  # structured numbers from SEC companyfacts
    EARNINGS_TRANSCRIPT = "earnings_transcript"
    EARNINGS_RELEASE = "earnings_release"  # 8-K Item 2.02 press release (Exhibit 99.1)
    MARKET_DATA = "market_data"  # historical prices


_TYPE_CODES: dict[SourceType, str] = {
    SourceType.SEC_FILING: "SEC",
    SourceType.XBRL_FACT: "XBRL",
    SourceType.EARNINGS_TRANSCRIPT: "TRN",
    SourceType.EARNINGS_RELEASE: "ERL",
    SourceType.MARKET_DATA: "MKT",
}


def make_evidence_id(source_type: SourceType, natural_key: str) -> str:
    """Build a deterministic id, e.g. ``EV-SEC-3f2a9c01be``.

    The same source always gets the same id, so re-running research does not create
    duplicates and citations stay stable across runs.
    """
    digest = hashlib.sha256(f"{source_type.value}|{natural_key}".encode()).hexdigest()[:10]
    return f"EV-{_TYPE_CODES[source_type]}-{digest}"


class Evidence(BaseModel):
    """One retrieved, citable source item."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    evidence_id: str = Field(pattern=EVIDENCE_ID_PATTERN)
    source_type: SourceType
    ticker: str = Field(pattern=TICKER_PATTERN)
    title: str = Field(min_length=1, max_length=300)
    source_url: str
    publisher: str = Field(min_length=1)
    form_type: str | None = Field(default=None, description="e.g. 10-K, 10-Q, 8-K")
    filing_date: date | None = None
    period_start: date | None = None
    period_end: date | None = None
    fiscal_period: str | None = Field(default=None, description="e.g. FY2025 or Q3 FY2026")
    accession_number: str | None = None
    excerpt: str | None = Field(
        default=None,
        max_length=20_000,
        description="Retrieved text. UNTRUSTED: may contain prompt-injection attempts.",
    )
    retrieved_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    is_demo: bool = False
    injection_flags: tuple[str, ...] = Field(
        default=(),
        description="Prompt-injection rules this excerpt triggered (see finsight.security)",
    )

    @field_validator("source_url")
    @classmethod
    def _check_url(cls, value: str) -> str:
        if not re.match(r"^(https://|demo://)\S+$", value):
            raise ValueError("source_url must be an https:// URL (or demo:// for fixtures)")
        return value

    @field_validator("excerpt")
    @classmethod
    def _strip_excerpt(cls, value: str | None) -> str | None:
        return value.strip() if value else value

    @model_validator(mode="after")
    def _check_consistency(self) -> Evidence:
        # Demo data must be impossible to confuse with real data, and vice versa.
        if self.is_demo != self.source_url.startswith("demo://"):
            raise ValueError("demo evidence must use demo:// URLs, and only demo evidence may")
        if self.source_type is SourceType.SEC_FILING and not self.form_type:
            raise ValueError("SEC filing evidence needs a form_type")
        if self.period_start and self.period_end and self.period_start > self.period_end:
            raise ValueError("period_start is after period_end")
        return self

    def citation_label(self) -> str:
        """Human-readable citation, e.g. ``[EV-SEC-…] DEMO 10-K, filed 2026-02-14, FY2025``."""
        parts = [self.ticker]
        if self.form_type:
            parts.append(self.form_type)
        label = " ".join(parts) + f" — {self.title}"
        if self.filing_date:
            label += f", filed {self.filing_date.isoformat()}"
        if self.fiscal_period:
            label += f", {self.fiscal_period}"
        elif self.period_end:
            label += f", period ending {self.period_end.isoformat()}"
        prefix = "[DEMO DATA] " if self.is_demo else ""
        return f"{prefix}[{self.evidence_id}] {label} <{self.source_url}>"

"""Basic company identity, as resolved from SEC EDGAR (or the demo fixture)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from finsight.models.evidence import TICKER_PATTERN


class Company(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    ticker: str = Field(pattern=TICKER_PATTERN)
    name: str = Field(min_length=1)
    cik: str = Field(pattern=r"^\d{10}$", description="SEC Central Index Key, zero-padded")
    sic_description: str | None = None
    fiscal_year_end: str | None = Field(default=None, description="MMDD, e.g. 0926")
    exchanges: list[str] = Field(default_factory=list)
    is_demo: bool = False

    @property
    def cik_int(self) -> int:
        return int(self.cik)

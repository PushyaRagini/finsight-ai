"""Load and validate the bundled demo fixture.

The fixture describes a FICTIONAL company, "Demo Analytics Corp." (ticker DEMO). Every
evidence item is marked ``is_demo=True`` and uses ``demo://`` URLs, and the loader
refuses to return anything that breaks those rules.
"""

from __future__ import annotations

import json
from functools import lru_cache
from importlib import resources

from pydantic import BaseModel, ConfigDict, Field, model_validator

from finsight.models.evidence import Evidence
from finsight.models.financials import FinancialFact, PriceSeries

FIXTURE_PACKAGE = "finsight.demo.fixtures"
FIXTURE_FILE = "demo_company.json"


class CompanyProfile(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    ticker: str
    name: str
    cik: str = Field(pattern=r"^\d{10}$")
    sector: str
    description: str
    fiscal_year_end: str = Field(pattern=r"^\d{2}-\d{2}$", description="MM-DD")


class DemoDataset(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    notice: str
    is_demo: bool
    company: CompanyProfile
    evidence: list[Evidence]
    facts: list[FinancialFact]
    prices: PriceSeries
    transcript_available: bool = True

    @model_validator(mode="after")
    def _check_integrity(self) -> DemoDataset:
        if not self.is_demo or "SYNTHETIC" not in self.notice.upper():
            raise ValueError("demo fixture must be explicitly labelled as synthetic demo data")
        ids = {e.evidence_id for e in self.evidence}
        if len(ids) != len(self.evidence):
            raise ValueError("duplicate evidence ids in demo fixture")
        for item in self.evidence:
            if not item.is_demo:
                raise ValueError(f"{item.evidence_id} is not marked is_demo")
            if item.ticker != self.company.ticker:
                raise ValueError(f"{item.evidence_id} has the wrong ticker")
        dangling = {f.evidence_id for f in self.facts} - ids
        if self.prices.evidence_id not in ids:
            dangling.add(self.prices.evidence_id)
        if dangling:
            raise ValueError(f"facts/prices cite unknown evidence: {sorted(dangling)}")
        return self

    def facts_for(self, concept: str, fiscal_period: str = "FY") -> list[FinancialFact]:
        return sorted(
            (f for f in self.facts if f.concept == concept and f.fiscal_period == fiscal_period),
            key=lambda f: f.period_end,
        )


@lru_cache(maxsize=1)
def load_demo_dataset() -> DemoDataset:
    """Read the packaged JSON fixture and validate it against the models."""
    raw = resources.files(FIXTURE_PACKAGE).joinpath(FIXTURE_FILE).read_text(encoding="utf-8")
    return DemoDataset.model_validate(json.loads(raw))

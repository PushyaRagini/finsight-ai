"""The research memo and the Critic's verdicts.

Every sentence of substance in a memo is a ``Claim`` labelled as one of:

* FACT — something a source says (must cite evidence ids),
* CALCULATION — a number our code computed (must name the metric(s)),
* INTERPRETATION — the analyst's judgement (must point to the facts/calculations behind it).

This labelling is what lets readers, and the Critic, separate data from opinion.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator

from finsight.models.evidence import EVIDENCE_ID_PATTERN

DISCLAIMER = (
    "This memo is an automated research summary for educational purposes only. It is not "
    "investment advice, not a recommendation to buy, sell or hold any security, and does not "
    "account for any individual's circumstances. Verify all figures against the cited sources."
)
DEMO_BANNER = (
    "DEMO MODE: this memo is built from SYNTHETIC fixture data about a FICTIONAL company. "
    "None of the figures describe a real business."
)


class ClaimType(StrEnum):
    FACT = "fact"
    CALCULATION = "calculation"
    INTERPRETATION = "interpretation"


class Stance(StrEnum):
    BULLISH = "bullish"
    BEARISH = "bearish"
    NEUTRAL = "neutral"


class Claim(BaseModel):
    """One checkable statement in the memo."""

    model_config = ConfigDict(extra="forbid")

    claim_id: str = Field(pattern=r"^C\d{1,4}$")
    text: str = Field(min_length=1, max_length=1000)
    claim_type: ClaimType
    stance: Stance = Stance.NEUTRAL
    evidence_ids: list[str] = Field(default_factory=list)
    metric_names: list[str] = Field(default_factory=list)
    supporting_claim_ids: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_grounding(self) -> Claim:
        for eid in self.evidence_ids:
            if not re.match(EVIDENCE_ID_PATTERN, eid):
                raise ValueError(f"malformed evidence id: {eid!r}")
        if self.claim_type is ClaimType.FACT and not self.evidence_ids:
            raise ValueError(f"{self.claim_id}: a FACT must cite at least one evidence id")
        if self.claim_type is ClaimType.CALCULATION and not self.metric_names:
            raise ValueError(f"{self.claim_id}: a CALCULATION must name the metric(s) it uses")
        if self.claim_type is ClaimType.INTERPRETATION and not (
            self.supporting_claim_ids or self.evidence_ids or self.metric_names
        ):
            raise ValueError(f"{self.claim_id}: an INTERPRETATION must say what it is based on")
        return self


class MemoSection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    heading: str = Field(min_length=1, max_length=120)
    claims: list[Claim] = Field(default_factory=list)


class ResearchMemo(BaseModel):
    """The final deliverable."""

    model_config = ConfigDict(extra="forbid")

    ticker: str
    company_name: str
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    is_demo: bool = False
    summary: list[Claim] = Field(default_factory=list)
    sections: list[MemoSection] = Field(default_factory=list)
    data_gaps: list[str] = Field(
        default_factory=list, description="Sources that were unavailable, stated plainly"
    )
    disclaimer: str = DISCLAIMER
    revision: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def _check_claims(self) -> ResearchMemo:
        ids = [c.claim_id for c in self.all_claims()]
        if len(ids) != len(set(ids)):
            raise ValueError("claim ids must be unique within a memo")
        known = set(ids)
        for claim in self.all_claims():
            missing = set(claim.supporting_claim_ids) - known
            if missing:
                raise ValueError(f"{claim.claim_id} refers to unknown claims {sorted(missing)}")
        return self

    def all_claims(self) -> list[Claim]:
        return [*self.summary, *(c for s in self.sections for c in s.claims)]

    def claims_by_stance(self, stance: Stance) -> list[Claim]:
        return [c for c in self.all_claims() if c.stance is stance]

    def cited_evidence_ids(self) -> set[str]:
        return {eid for c in self.all_claims() for eid in c.evidence_ids}

    def cited_metric_names(self) -> set[str]:
        return {m for c in self.all_claims() for m in c.metric_names}


class Verdict(StrEnum):
    SUPPORTED = "supported"
    UNSUPPORTED = "unsupported"  # evidence does not back the claim
    CONTRADICTED = "contradicted"  # evidence says otherwise
    INVALID_CITATION = "invalid_citation"  # cites an id that does not exist
    MISLABELLED = "mislabelled"  # e.g. an opinion labelled as FACT


class ClaimCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: str
    verdict: Verdict
    reason: str = Field(min_length=1)


class CriticReport(BaseModel):
    """The Critic's review of one memo revision."""

    model_config = ConfigDict(extra="forbid")

    memo_revision: int = Field(ge=0)
    checks: list[ClaimCheck] = Field(default_factory=list)
    revision_requests: list[str] = Field(default_factory=list)

    @property
    def failed_checks(self) -> list[ClaimCheck]:
        return [c for c in self.checks if c.verdict is not Verdict.SUPPORTED]

    @property
    def approved(self) -> bool:
        return not self.failed_checks and not self.revision_requests

    @property
    def support_rate(self) -> float | None:
        if not self.checks:
            return None
        return 1 - len(self.failed_checks) / len(self.checks)

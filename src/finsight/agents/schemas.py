"""Data passed to and returned from the language model.

The *output* schemas (``CommentaryExtraction``, ``MemoDraft``, ``ClaimReviewBatch``) are
deliberately simple so they work as JSON-schema structured outputs. Strict rules (id
formats, grounding) are enforced afterwards by the domain models and the Critic, so a model
cannot bypass them.

The *context* models carry the same information as the prompt in structured form; the
offline demo provider reads them instead of the prompt text.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from finsight.models import Claim, Evidence, RiskFlag

ClaimTypeLit = Literal["fact", "calculation", "interpretation"]
StanceLit = Literal["bullish", "bearish", "neutral"]


# --- LLM outputs ---------------------------------------------------------------------------
class CommentaryPoint(BaseModel):
    text: str = Field(description="One point management made, paraphrased faithfully")
    evidence_id: str = Field(description="The evidence_id of the passage it came from")
    topic: Literal[
        "growth", "margins", "costs", "guidance", "customers", "capital", "risk", "other"
    ]
    tone: Literal["positive", "negative", "neutral"]


class CommentaryExtraction(BaseModel):
    points: list[CommentaryPoint]


class DraftClaim(BaseModel):
    claim_id: str = Field(description="C1, C2, ... unique within the memo")
    text: str
    claim_type: ClaimTypeLit
    stance: StanceLit
    evidence_ids: list[str] = Field(default_factory=list)
    metric_names: list[str] = Field(default_factory=list)
    supporting_claim_ids: list[str] = Field(default_factory=list)


class DraftSection(BaseModel):
    heading: str
    claims: list[DraftClaim]


class MemoDraft(BaseModel):
    summary: list[DraftClaim] = Field(description="3-5 most important claims")
    sections: list[DraftSection]


class ClaimReview(BaseModel):
    claim_id: str
    verdict: Literal["supported", "unsupported", "contradicted"]
    reason: str


class ClaimReviewBatch(BaseModel):
    reviews: list[ClaimReview]


# --- Contexts ------------------------------------------------------------------------------
class MetricView(BaseModel):
    name: str
    label: str
    display: str
    period: str | None
    category: str


class FactView(BaseModel):
    label: str
    display: str
    period: str
    evidence_id: str


class EvidenceView(BaseModel):
    evidence_id: str
    source_type: str
    title: str
    form_type: str | None = None
    filing_date: str | None = None
    period: str | None = None
    flagged: bool = False


class CommentaryContext(BaseModel):
    ticker: str
    company_name: str
    passages: list[Evidence]


class WriterContext(BaseModel):
    ticker: str
    company_name: str
    is_demo: bool
    metrics: list[MetricView]
    facts: list[FactView]
    risk_flags: list[RiskFlag]
    evidence: list[EvidenceView]
    commentary: list[CommentaryPoint]
    data_gaps: list[str]
    revision: int
    critic_feedback: list[str]


class ReviewContext(BaseModel):
    claims: list[Claim]
    evidence: list[Evidence]

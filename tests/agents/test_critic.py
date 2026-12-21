"""The Critic's deterministic checks."""

from __future__ import annotations

from datetime import date

import pytest

from finsight.agents.critic import check_claims
from finsight.evidence_store import EvidenceStore
from finsight.models import (
    AnalysisResult,
    CalculatedMetric,
    Claim,
    ClaimType,
    Evidence,
    MemoSection,
    ResearchMemo,
    SourceType,
    Verdict,
    make_evidence_id,
)


@pytest.fixture
def transcript() -> Evidence:
    return Evidence(
        evidence_id=make_evidence_id(SourceType.EARNINGS_TRANSCRIPT, "test|q4"),
        source_type=SourceType.EARNINGS_TRANSCRIPT,
        ticker="TEST",
        title="Q4 call",
        source_url="https://example.com/q4",
        publisher="Test",
        filing_date=date(2026, 2, 1),
        excerpt="Subscription revenue grew 18% and churn fell.",
    )


@pytest.fixture
def analysis(sample_evidence: Evidence) -> AnalysisResult:
    return AnalysisResult(
        ticker="TEST",
        metrics=[
            CalculatedMetric(
                name="gross_margin_fy2025",
                label="Gross margin",
                value=0.488,
                unit="ratio",
                formula="GrossProfit / Revenues",
                input_evidence_ids=[sample_evidence.evidence_id],
            ),
            CalculatedMetric(
                name="fcf_margin_fy2025",
                label="FCF margin",
                value=None,
                unit="ratio",
                formula="FCF / Revenues",
                note="no cash flow data",
            ),
        ],
    )


def _memo(*claims: Claim) -> ResearchMemo:
    return ResearchMemo(
        ticker="TEST",
        company_name="Test Inc",
        sections=[MemoSection(heading="Findings", claims=list(claims))],
    )


def _verdicts(
    memo: ResearchMemo, ev: list[Evidence], analysis: AnalysisResult
) -> dict[str, Verdict]:
    checks, _ = check_claims(memo, EvidenceStore(ev), analysis, [])
    return {c.claim_id: c.verdict for c in checks}


def test_grounded_claims_pass(
    sample_evidence: Evidence, transcript: Evidence, analysis: AnalysisResult
) -> None:
    memo = _memo(
        Claim(
            claim_id="C1",
            text="Gross margin was 48.8% in FY2025.",
            claim_type=ClaimType.CALCULATION,
            metric_names=["gross_margin_fy2025"],
            evidence_ids=[sample_evidence.evidence_id],
        ),
        Claim(
            claim_id="C2",
            text="Management said subscription revenue grew 18%.",
            claim_type=ClaimType.FACT,
            evidence_ids=[transcript.evidence_id],
        ),
        Claim(
            claim_id="C3",
            text="Margins near 48.8% suggest pricing power.",
            claim_type=ClaimType.INTERPRETATION,
            supporting_claim_ids=["C1"],
        ),
    )
    assert set(_verdicts(memo, [sample_evidence, transcript], analysis).values()) == {
        Verdict.SUPPORTED
    }


def test_each_kind_of_failure_is_caught(
    sample_evidence: Evidence, transcript: Evidence, analysis: AnalysisResult
) -> None:
    flagged = transcript.model_copy(
        update={
            "evidence_id": make_evidence_id(SourceType.EARNINGS_TRANSCRIPT, "test|bad"),
            "injection_flags": ["instruction_override"],
        }
    )
    memo = _memo(
        Claim(
            claim_id="C1",
            text="Gross margin was 52.0%.",
            claim_type=ClaimType.CALCULATION,
            metric_names=["gross_margin_fy2025"],
        ),
        Claim(
            claim_id="C2",
            text="Revenue was large.",
            claim_type=ClaimType.FACT,
            evidence_ids=["EV-SEC-0000000000"],
        ),
        Claim(
            claim_id="C3",
            text="Net margin is good.",
            claim_type=ClaimType.CALCULATION,
            metric_names=["net_margin_fy2030"],
        ),
        Claim(
            claim_id="C4",
            text="FCF margin unknown.",
            claim_type=ClaimType.CALCULATION,
            metric_names=["fcf_margin_fy2025"],
        ),
        Claim(
            claim_id="C5",
            text="Management is confident.",
            claim_type=ClaimType.FACT,
            evidence_ids=[flagged.evidence_id],
        ),
        Claim(
            claim_id="C6",
            text="This could lift margins to 60.0%.",
            claim_type=ClaimType.INTERPRETATION,
            supporting_claim_ids=["C1"],
        ),
    )
    v = _verdicts(memo, [sample_evidence, transcript, flagged], analysis)
    assert v == {
        "C1": Verdict.UNSUPPORTED,  # wrong number
        "C2": Verdict.INVALID_CITATION,  # evidence never retrieved
        "C3": Verdict.INVALID_CITATION,  # metric does not exist
        "C4": Verdict.UNSUPPORTED,  # metric could not be computed
        "C5": Verdict.UNSUPPORTED,  # relies on a prompt-injection-flagged passage
        "C6": Verdict.MISLABELLED,  # interpretation invents a number
    }


def test_advice_language_triggers_revision_request(
    sample_evidence: Evidence, analysis: AnalysisResult
) -> None:
    memo = _memo(
        Claim(
            claim_id="C1",
            text="We recommend investors buy the stock.",
            claim_type=ClaimType.INTERPRETATION,
            metric_names=["gross_margin_fy2025"],
        )
    )
    _, requests = check_claims(memo, EvidenceStore([sample_evidence]), analysis, [])
    assert any("investment-advice" in r for r in requests)

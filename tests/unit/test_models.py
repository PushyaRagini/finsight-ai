from datetime import date

import pytest
from pydantic import ValidationError

from finsight.models import (
    CalculatedMetric,
    Claim,
    ClaimCheck,
    ClaimType,
    CriticReport,
    Evidence,
    FinancialFact,
    MemoSection,
    PricePoint,
    ResearchMemo,
    SourceType,
    Stance,
    Verdict,
    make_evidence_id,
)

EID = make_evidence_id(SourceType.XBRL_FACT, "x")


def test_evidence_id_is_deterministic_and_well_formed() -> None:
    a = make_evidence_id(SourceType.SEC_FILING, "AAPL|0000320193-25-000001")
    assert a == make_evidence_id(SourceType.SEC_FILING, "AAPL|0000320193-25-000001")
    assert a != make_evidence_id(SourceType.SEC_FILING, "AAPL|other")
    assert a.startswith("EV-SEC-") and len(a) == len("EV-SEC-") + 10


def test_evidence_citation_label(sample_evidence: Evidence) -> None:
    label = sample_evidence.citation_label()
    assert sample_evidence.evidence_id in label
    assert "10-K" in label and "filed 2026-02-20" in label and "FY2025" in label
    assert "DEMO DATA" not in label


def test_evidence_rejects_non_https_url(sample_evidence: Evidence) -> None:
    data = sample_evidence.model_dump()
    data["source_url"] = "http://insecure.example.com/x"
    with pytest.raises(ValidationError):
        Evidence(**data)


def test_demo_flag_and_demo_url_must_agree(sample_evidence: Evidence) -> None:
    data = sample_evidence.model_dump()
    with pytest.raises(ValidationError, match="demo"):
        Evidence(**{**data, "is_demo": True})  # demo flag with real URL
    with pytest.raises(ValidationError, match="demo"):
        Evidence(**{**data, "source_url": "demo://x"})  # demo URL without flag


def test_sec_filing_needs_form_type(sample_evidence: Evidence) -> None:
    with pytest.raises(ValidationError, match="form_type"):
        Evidence(**{**sample_evidence.model_dump(), "form_type": None})


def test_evidence_is_immutable(sample_evidence: Evidence) -> None:
    with pytest.raises(ValidationError):
        sample_evidence.title = "changed"  # type: ignore[misc]


def test_financial_fact_validates_fiscal_period() -> None:
    kwargs = dict(
        concept="Revenues",
        label="Revenue",
        value=1.0,
        unit="USD",
        period_end=date(2025, 12, 31),
        fiscal_year=2025,
        form_type="10-K",
        evidence_id=EID,
    )
    assert FinancialFact(fiscal_period="FY", **kwargs).value == 1.0
    with pytest.raises(ValidationError):
        FinancialFact(fiscal_period="H1", **kwargs)


def test_price_point_rejects_inconsistent_bar() -> None:
    with pytest.raises(ValidationError):
        PricePoint(day=date(2026, 1, 2), open=10, high=9, low=8, close=9.5, volume=1)


def test_calculated_metric_requires_audit_trail() -> None:
    with pytest.raises(ValidationError, match="evidence"):
        CalculatedMetric(name="m", label="m", value=0.5, unit="ratio", formula="a/b")
    with pytest.raises(ValidationError, match="note"):
        CalculatedMetric(name="m", label="m", value=None, unit="ratio", formula="a/b")
    ok = CalculatedMetric(
        name="m", label="m", value=None, unit="ratio", formula="a/b", note="denominator was zero"
    )
    assert ok.value is None


def test_fact_claim_must_cite_evidence() -> None:
    with pytest.raises(ValidationError, match="FACT"):
        Claim(claim_id="C1", text="Revenue was $1.5B", claim_type=ClaimType.FACT)


def test_calculation_claim_must_name_metric() -> None:
    with pytest.raises(ValidationError, match="CALCULATION"):
        Claim(
            claim_id="C1",
            text="Margin is 60%",
            claim_type=ClaimType.CALCULATION,
            evidence_ids=[EID],
        )


def test_interpretation_must_have_a_basis() -> None:
    with pytest.raises(ValidationError, match="INTERPRETATION"):
        Claim(claim_id="C1", text="Looks great", claim_type=ClaimType.INTERPRETATION)


def test_claim_rejects_malformed_evidence_id() -> None:
    with pytest.raises(ValidationError, match="malformed"):
        Claim(claim_id="C1", text="x", claim_type=ClaimType.FACT, evidence_ids=["made-up-1"])


def _memo() -> ResearchMemo:
    fact = Claim(
        claim_id="C1",
        text="FY2025 revenue was $1.55B.",
        claim_type=ClaimType.FACT,
        evidence_ids=[EID],
    )
    calc = Claim(
        claim_id="C2",
        text="Revenue grew 12.0%.",
        claim_type=ClaimType.CALCULATION,
        metric_names=["revenue_growth_fy2025"],
        stance=Stance.BULLISH,
    )
    view = Claim(
        claim_id="C3",
        text="Growth looks durable.",
        claim_type=ClaimType.INTERPRETATION,
        supporting_claim_ids=["C1", "C2"],
        stance=Stance.BULLISH,
    )
    return ResearchMemo(
        ticker="TEST",
        company_name="Test Co",
        summary=[fact],
        sections=[MemoSection(heading="Growth", claims=[calc, view])],
    )


def test_memo_helpers() -> None:
    memo = _memo()
    assert [c.claim_id for c in memo.all_claims()] == ["C1", "C2", "C3"]
    assert memo.cited_evidence_ids() == {EID}
    assert memo.cited_metric_names() == {"revenue_growth_fy2025"}
    assert len(memo.claims_by_stance(Stance.BULLISH)) == 2
    assert "not investment advice" in memo.disclaimer


def test_memo_rejects_duplicate_or_dangling_claim_ids() -> None:
    memo = _memo()
    dup = memo.model_dump()
    dup["sections"][0]["claims"][0]["claim_id"] = "C1"
    with pytest.raises(ValidationError, match="unique"):
        ResearchMemo(**dup)
    dangling = memo.model_dump()
    dangling["sections"][0]["claims"][1]["supporting_claim_ids"] = ["C99"]
    with pytest.raises(ValidationError, match="unknown claims"):
        ResearchMemo(**dangling)


def test_critic_report_approval() -> None:
    good = CriticReport(
        memo_revision=0,
        checks=[ClaimCheck(claim_id="C1", verdict=Verdict.SUPPORTED, reason="matches XBRL value")],
    )
    assert good.approved and good.support_rate == 1.0
    bad = CriticReport(
        memo_revision=0,
        checks=[
            ClaimCheck(claim_id="C1", verdict=Verdict.SUPPORTED, reason="ok"),
            ClaimCheck(claim_id="C2", verdict=Verdict.INVALID_CITATION, reason="unknown id"),
        ],
    )
    assert not bad.approved and bad.support_rate == 0.5
    assert [c.claim_id for c in bad.failed_checks] == ["C2"]
    assert CriticReport(memo_revision=1).support_rate is None

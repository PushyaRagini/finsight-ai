import pytest

from finsight.evidence_store import (
    EvidenceConflictError,
    EvidenceStore,
    find_unknown_metrics,
    find_unresolved_citations,
)
from finsight.models import (
    CalculatedMetric,
    Claim,
    ClaimType,
    Evidence,
    ResearchMemo,
    SourceType,
    make_evidence_id,
)


def test_add_get_and_idempotency(sample_evidence: Evidence) -> None:
    store = EvidenceStore()
    store.add(sample_evidence)
    store.add(sample_evidence.model_copy())  # same content: no-op
    assert len(store) == 1
    assert store.get(sample_evidence.evidence_id) == sample_evidence
    assert sample_evidence.evidence_id in store
    assert store.by_type(SourceType.SEC_FILING) == [sample_evidence]
    assert store.by_type(SourceType.MARKET_DATA) == []


def test_conflicting_content_for_same_id_is_rejected(sample_evidence: Evidence) -> None:
    store = EvidenceStore([sample_evidence])
    with pytest.raises(EvidenceConflictError):
        store.add(sample_evidence.model_copy(update={"title": "Something else"}))


def test_detects_fabricated_citations(sample_evidence: Evidence) -> None:
    store = EvidenceStore([sample_evidence])
    fake = make_evidence_id(SourceType.SEC_FILING, "never-retrieved")
    memo = ResearchMemo(
        ticker="TEST",
        company_name="Test Co",
        summary=[
            Claim(
                claim_id="C1",
                text="real",
                claim_type=ClaimType.FACT,
                evidence_ids=[sample_evidence.evidence_id],
            ),
            Claim(
                claim_id="C2",
                text="invented",
                claim_type=ClaimType.FACT,
                evidence_ids=[sample_evidence.evidence_id, fake],
            ),
        ],
    )
    assert find_unresolved_citations(memo, store) == {"C2": [fake]}


def test_detects_unknown_or_uncomputed_metrics(sample_evidence: Evidence) -> None:
    metrics = [
        CalculatedMetric(
            name="gross_margin",
            label="Gross margin",
            value=0.6,
            unit="ratio",
            formula="GrossProfit / Revenues",
            input_evidence_ids=[sample_evidence.evidence_id],
        ),
        CalculatedMetric(
            name="pe_ratio",
            label="P/E",
            value=None,
            unit="x",
            formula="Price / EPS",
            note="EPS was negative",
        ),
    ]
    memo = ResearchMemo(
        ticker="TEST",
        company_name="Test Co",
        summary=[
            Claim(
                claim_id="C1",
                text="ok",
                claim_type=ClaimType.CALCULATION,
                metric_names=["gross_margin"],
            ),
            Claim(
                claim_id="C2",
                text="bad",
                claim_type=ClaimType.CALCULATION,
                metric_names=["pe_ratio", "made_up"],
            ),
        ],
    )
    assert find_unknown_metrics(memo, metrics) == {"C2": ["pe_ratio", "made_up"]}

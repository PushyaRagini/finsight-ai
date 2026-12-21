"""Deterministic checks the Critic runs on every memo draft.

These need no LLM, so they are exact and cannot be talked out of a verdict:

1. Every cited evidence id exists in the evidence store.
2. Every cited metric exists and was actually computed.
3. Every percentage, dollar amount and multiple in a claim matches a cited metric, a fact
   from cited evidence, or a number in the cited source text.
4. Interpretations introduce no new numbers.
5. No claim relies on evidence flagged for prompt injection.
6. No investment-advice language.

The LLM review (whether a text passage really supports a FACT claim) is layered on top in
``nodes.critic``.
"""

from __future__ import annotations

import re

from finsight.agents.formatting import extract_numbers, token_matches
from finsight.evidence_store import EvidenceStore
from finsight.models import (
    AnalysisResult,
    CalculatedMetric,
    Claim,
    ClaimCheck,
    ClaimType,
    FinancialFact,
    ResearchMemo,
    Verdict,
)

ADVICE_PATTERN = re.compile(
    r"\b(strong )?(buy|sell|hold) (rating|the stock|the shares|recommendation)\b|"
    r"\bprice target\b|\byou should\b|\bwe recommend\b|\binvestors should (buy|sell)\b|"
    r"\b(over|under)weight rating\b",
    re.IGNORECASE,
)


def check_claims(
    memo: ResearchMemo,
    store: EvidenceStore,
    analysis: AnalysisResult | None,
    facts: list[FinancialFact],
) -> tuple[list[ClaimCheck], list[str]]:
    """Returns per-claim checks (only failures and deterministic passes) and memo-level
    revision requests."""
    metrics = {m.name: m for m in (analysis.metrics if analysis else [])}
    facts_by_evidence: dict[str, list[FinancialFact]] = {}
    for f in facts:
        facts_by_evidence.setdefault(f.evidence_id, []).append(f)
    claims = {c.claim_id: c for c in memo.all_claims()}

    checks: list[ClaimCheck] = []
    for claim in memo.all_claims():
        problem = _check_one(claim, claims, store, metrics, facts_by_evidence)
        if problem:
            checks.append(
                ClaimCheck(claim_id=claim.claim_id, verdict=problem[0], reason=problem[1])
            )
        else:
            checks.append(
                ClaimCheck(
                    claim_id=claim.claim_id,
                    verdict=Verdict.SUPPORTED,
                    reason="citations resolve and all numbers match sources",
                )
            )

    requests: list[str] = []
    advice = [c.claim_id for c in memo.all_claims() if ADVICE_PATTERN.search(c.text)]
    if advice:
        requests.append(f"Remove investment-advice language from {', '.join(advice)}.")
    if not memo.all_claims():
        requests.append("The memo has no claims; write the memo.")
    return checks, requests


def _check_one(
    claim: Claim,
    claims: dict[str, Claim],
    store: EvidenceStore,
    metrics: dict[str, CalculatedMetric],
    facts_by_evidence: dict[str, list[FinancialFact]],
) -> tuple[Verdict, str] | None:
    missing_ev = [e for e in claim.evidence_ids if e not in store]
    if missing_ev:
        return Verdict.INVALID_CITATION, f"cites evidence that was never retrieved: {missing_ev}"
    unknown = [m for m in claim.metric_names if m not in metrics]
    if unknown:
        return Verdict.INVALID_CITATION, f"cites metrics that do not exist: {unknown}"
    uncomputed = [m for m in claim.metric_names if metrics[m].value is None]
    if uncomputed:
        return Verdict.UNSUPPORTED, f"cites metrics that could not be computed: {uncomputed}"
    flagged = [e for e in claim.evidence_ids if (ev := store.get(e)) and ev.injection_flags]
    if flagged:
        return Verdict.UNSUPPORTED, (
            "relies on a passage flagged for possible prompt injection "
            f"({flagged}); use another source"
        )

    # metrics were checked above, so every cited metric has a value here
    values: list[tuple[float, str]] = [
        (v, metrics[m].unit) for m in claim.metric_names if (v := metrics[m].value) is not None
    ]
    tokens = extract_numbers(claim.text)
    if not tokens:
        return None
    if claim.claim_type is ClaimType.INTERPRETATION:
        # numbers allowed only if they repeat numbers from the claims it builds on
        support_text = " ".join(claims[c].text for c in claim.supporting_claim_ids if c in claims)
        allowed = extract_numbers(support_text)
        bad = [t.raw for t in tokens if not token_matches(t, values, allowed)]
        if bad:
            return Verdict.MISLABELLED, f"interpretation introduces new numbers: {bad}"
        return None

    source_tokens = []
    for eid in claim.evidence_ids:
        values += [(f.value, f.unit) for f in facts_by_evidence.get(eid, [])]
        ev = store.get(eid)
        if ev and ev.excerpt:
            source_tokens += extract_numbers(ev.excerpt)
    bad = [t.raw for t in tokens if not token_matches(t, values, source_tokens)]
    if bad:
        return Verdict.UNSUPPORTED, f"numbers not found in the cited sources: {bad}"
    return None

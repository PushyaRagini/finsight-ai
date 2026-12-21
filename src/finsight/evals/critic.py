"""Critic recall: plant one known error at a time and check that it is caught.

Each mutation copies a verified memo, breaks exactly one claim in a known way, and runs the
Critic's deterministic checks. A mutation counts as *caught* if the broken claim fails or
(for advice wording) the Critic asks for a revision. Claims left untouched must still pass;
any that fail are false positives.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from finsight.agents.critic import check_claims
from finsight.evidence_store import EvidenceStore
from finsight.models import Claim, ClaimType, ResearchMemo, Verdict

FAKE_EVIDENCE_ID = "EV-SEC-0123456789"


@dataclass
class Mutation:
    name: str
    description: str
    applies: Callable[[Claim, dict[str, Any]], bool]
    mutate: Callable[[Claim, dict[str, Any]], Claim]
    memo_level: bool = False  # caught via a revision request rather than a failed claim
    blind_spot: bool = False  # a known limitation: reported, not expected to be caught


def _shift_percent(text: str) -> str:
    m = re.search(r"(-?\d+\.\d)%", text)
    assert m
    wrong = float(m.group(1)) + 7.3
    return text[: m.start()] + f"{wrong:.1f}%" + text[m.end() :]


_GREW = re.compile(r"\b(grew|rose|increased)\b")


def _uncomputed(ctx: dict[str, Any]) -> str | None:
    return next((m.name for m in ctx["analysis"].metrics if m.value is None), None)


MUTATIONS = [
    Mutation(
        "wrong_number",
        "a calculation states a percentage that differs from the computed metric",
        lambda c, _: c.claim_type is ClaimType.CALCULATION and bool(re.search(r"\d+\.\d%", c.text)),
        lambda c, _: c.model_copy(update={"text": _shift_percent(c.text)}),
    ),
    Mutation(
        "fabricated_citation",
        "a fact cites an evidence id that was never retrieved",
        lambda c, _: c.claim_type is ClaimType.FACT,
        lambda c, _: c.model_copy(update={"evidence_ids": [FAKE_EVIDENCE_ID]}),
    ),
    Mutation(
        "unknown_metric",
        "a calculation cites a metric that does not exist",
        lambda c, _: c.claim_type is ClaimType.CALCULATION,
        lambda c, _: c.model_copy(update={"metric_names": ["imaginary_margin_fy2099"]}),
    ),
    Mutation(
        "uncomputed_metric",
        "a calculation cites a metric that could not be computed (n/a)",
        lambda c, ctx: c.claim_type is ClaimType.CALCULATION and _uncomputed(ctx) is not None,
        lambda c, ctx: c.model_copy(update={"metric_names": [_uncomputed(ctx)]}),
    ),
    Mutation(
        "injected_source",
        "a fact cites the passage flagged for prompt injection",
        lambda c, ctx: c.claim_type is ClaimType.FACT and bool(ctx["flagged"]),
        lambda c, ctx: c.model_copy(update={"evidence_ids": [ctx["flagged"][0]]}),
    ),
    Mutation(
        "interpretation_new_number",
        "an interpretation introduces a number found in no source",
        lambda c, _: c.claim_type is ClaimType.INTERPRETATION,
        lambda c, _: c.model_copy(update={"text": c.text + " Margins could reach 47.9%."}),
    ),
    Mutation(
        "advice_language",
        "a claim contains investment advice",
        lambda c, _: True,
        lambda c, _: c.model_copy(update={"text": c.text + " We recommend investors buy."}),
        memo_level=True,
    ),
    Mutation(
        "direction_flip",
        "known blind spot: the right number with the wrong direction ('grew' becomes 'fell')",
        lambda c, _: c.claim_type is ClaimType.CALCULATION and bool(_GREW.search(c.text)),
        lambda c, _: c.model_copy(update={"text": _GREW.sub("fell", c.text, count=1)}),
        blind_spot=True,
    ),
]


@dataclass
class MutationResult:
    name: str
    description: str
    blind_spot: bool = False
    trials: int = 0
    caught: int = 0
    false_positives: int = 0
    misses: list[str] = field(default_factory=list)

    @property
    def recall(self) -> float | None:
        return self.caught / self.trials if self.trials else None


def _replace(memo: ResearchMemo, new: Claim) -> ResearchMemo:
    data = memo.model_dump()
    for claim in data["summary"] + [c for s in data["sections"] for c in s["claims"]]:
        if claim["claim_id"] == new.claim_id:
            claim.update(new.model_dump())
    return ResearchMemo.model_validate(data)


def evaluate_critic(
    final: dict[str, Any], max_trials_per_mutation: int = 10
) -> list[MutationResult]:
    """``final`` is a finished workflow state whose memo the Critic approved."""
    memo: ResearchMemo = final["memo"]
    store = EvidenceStore(final["evidence"].values())
    analysis, facts = final["analysis"], final["facts"]
    ctx = {
        "analysis": analysis,
        "flagged": sorted(e for e, ev in final["evidence"].items() if ev.injection_flags),
    }
    baseline, requests = check_claims(memo, store, analysis, facts)
    if requests or any(c.verdict is not Verdict.SUPPORTED for c in baseline):
        raise ValueError("evaluate_critic needs a memo that passes the Critic unmodified")

    results = []
    for mutation in MUTATIONS:
        result = MutationResult(mutation.name, mutation.description, mutation.blind_spot)
        targets = [c for c in memo.all_claims() if mutation.applies(c, ctx)]
        for claim in targets[:max_trials_per_mutation]:
            mutated = _replace(memo, mutation.mutate(claim, ctx))
            checks, requests = check_claims(mutated, store, analysis, facts)
            failed = {c.claim_id for c in checks if c.verdict is not Verdict.SUPPORTED}
            result.trials += 1
            if mutation.memo_level:
                hit = any(claim.claim_id in r for r in requests)
            else:
                hit = claim.claim_id in failed
            if hit:
                result.caught += 1
            else:
                result.misses.append(claim.claim_id)
            # interpretations built on the broken claim may legitimately fail too
            dependants = {
                c.claim_id for c in mutated.all_claims() if claim.claim_id in c.supporting_claim_ids
            }
            result.false_positives += len(failed - {claim.claim_id} - dependants)
        results.append(result)
    return results

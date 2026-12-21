"""Offline, deterministic stand-in for an LLM, used in demo mode and tests.

It produces the same structured outputs a real model would, built by simple templates from
the structured context. No network, no API key, same result every run. Its prose is plain
on purpose: the point of demo mode is to show the pipeline (agents, grounding, critic loop),
not to imitate a model's writing.

If ``inject_error_on_first_draft`` is set, the first memo draft states one revenue growth
figure wrongly. It exists only so demo users can watch the Critic catch a bad number and
trigger a revision. The final memo never contains it.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import cast

from pydantic import BaseModel

from finsight.agents.schemas import (
    ClaimReview,
    ClaimReviewBatch,
    ClaimTypeLit,
    CommentaryContext,
    CommentaryExtraction,
    CommentaryPoint,
    DraftClaim,
    DraftSection,
    MemoDraft,
    MetricView,
    ReviewContext,
    StanceLit,
    WriterContext,
)
from finsight.llm.base import LLMError, T

DEMO_WRONG_GROWTH = "25.0%"
_TONE_STANCE: dict[str, StanceLit] = {"positive": "bullish", "negative": "bearish"}


class DemoProvider:
    name = "demo"

    def __init__(self, *, inject_error_on_first_draft: bool = False) -> None:
        self.inject_error_on_first_draft = inject_error_on_first_draft

    async def generate(
        self, *, purpose: str, system: str, prompt: str, schema: type[T], context: BaseModel
    ) -> T:
        if schema is CommentaryExtraction and isinstance(context, CommentaryContext):
            return cast(T, _extract_commentary(context))
        if schema is MemoDraft and isinstance(context, WriterContext):
            return cast(T, _write_memo(context, self.inject_error_on_first_draft))
        if schema is ClaimReviewBatch and isinstance(context, ReviewContext):
            return cast(
                T,
                ClaimReviewBatch(
                    reviews=[
                        ClaimReview(
                            claim_id=c.claim_id,
                            verdict="supported",
                            reason="demo provider: semantic review skipped; deterministic "
                            "checks applied",
                        )
                        for c in context.claims
                    ]
                ),
            )
        raise LLMError(f"demo provider cannot produce {schema.__name__} for {purpose}")


# --- commentary ------------------------------------------------------------------------------
_TOPICS = {
    "customers": ("customer", "churn", "client"),
    "costs": ("cost", "expense", "hosting"),
    "margins": ("margin",),
    "guidance": ("expect", "outlook", "guidance", "next year"),
    "capital": ("repurchase", "buyback", "dividend", "capital"),
    "growth": ("grew", "growth", "revenue", "record"),
}
# split after . ! ? but not after common company-name abbreviations ("Corp.", "Inc.")
_SENTENCE_END = re.compile(r"(?<!Corp)(?<!Inc)(?<!Co)(?<!Ltd)(?<=[.!?])\s+(?=[A-Z'\"])")
_NEGATIVE = ("pressure", "elevated", "decline", "lower", "headwind", "weak")
_POSITIVE = ("record", "strong", "healthy", "grew", "added", "growth", "increase")


def _extract_commentary(ctx: CommentaryContext) -> CommentaryExtraction:
    points: list[CommentaryPoint] = []
    for passage in ctx.passages:
        text = re.sub(r"^\[SYNTHETIC\]\s*", "", passage.excerpt or "").strip()
        text = re.sub(r"^[A-Z]{2,4}:\s*", "", text)  # drop speaker labels like "CEO:"
        sentences = [s.strip() for s in _SENTENCE_END.split(text) if len(s.strip()) > 20]
        for sentence in sentences[:2]:
            lower = sentence.lower()
            topic = next(
                (t for t, words in _TOPICS.items() if any(w in lower for w in words)), "other"
            )
            tone = (
                "negative"
                if any(w in lower for w in _NEGATIVE)
                else "positive"
                if any(w in lower for w in _POSITIVE)
                else "neutral"
            )
            points.append(
                CommentaryPoint(
                    text=sentence, evidence_id=passage.evidence_id, topic=topic, tone=tone
                )
            )
    return CommentaryExtraction(points=points[:8])


# --- memo ------------------------------------------------------------------------------------
class _Builder:
    def __init__(self) -> None:
        self.n = 0

    def claim(
        self,
        text: str,
        kind: ClaimTypeLit,
        stance: StanceLit = "neutral",
        *,
        metrics: Sequence[str] = (),
        evidence: Sequence[str] = (),
        supports: Sequence[str] = (),
    ) -> DraftClaim:
        self.n += 1
        return DraftClaim(
            claim_id=f"C{self.n}",
            text=text,
            claim_type=kind,
            stance=stance,
            metric_names=list(metrics),
            evidence_ids=list(evidence),
            supporting_claim_ids=list(supports),
        )


def _latest_fy(metrics: dict[str, MetricView]) -> int | None:
    years = [
        int(m.group(1)) for name in metrics if (m := re.match(r"revenue_growth_fy(\d{4})$", name))
    ]
    years += [
        int(m.group(1)) for name in metrics if (m := re.match(r"net_margin_fy(\d{4})$", name))
    ]
    return max(years) if years else None


def _pct(view: MetricView) -> float:
    return float(view.display.rstrip("%"))


def _write_memo(ctx: WriterContext, inject_error: bool) -> MemoDraft:
    m = {v.name: v for v in ctx.metrics if v.display != "n/a"}
    b = _Builder()
    summary: list[DraftClaim] = []
    sections: list[DraftSection] = []
    fy = _latest_fy(m)

    def has(*names: str) -> bool:
        return all(n in m for n in names)

    if fy is not None:
        growth, prev_growth = f"revenue_growth_fy{fy}", f"revenue_growth_fy{fy - 1}"
        margin, gross, prev_gross = (
            f"net_margin_fy{fy}",
            f"gross_margin_fy{fy}",
            f"gross_margin_fy{fy - 1}",
        )
        fcf, conv = f"free_cash_flow_fy{fy}", f"fcf_conversion_fy{fy}"

        # Summary
        if has(growth):
            shown = DEMO_WRONG_GROWTH if inject_error and ctx.revision == 0 else m[growth].display
            stance: StanceLit = (
                "bullish"
                if _pct(m[growth]) > 5
                else ("bearish" if _pct(m[growth]) < 0 else "neutral")
            )
            summary.append(
                b.claim(f"Revenue grew {shown} in FY{fy}.", "calculation", stance, metrics=[growth])
            )
        if has(margin, gross):
            summary.append(
                b.claim(
                    f"FY{fy} net margin was {m[margin].display} on a gross margin of "
                    f"{m[gross].display}.",
                    "calculation",
                    "bullish" if _pct(m[margin]) > 10 else "neutral",
                    metrics=[margin, gross],
                )
            )
        if has(fcf, conv):
            summary.append(
                b.claim(
                    f"Free cash flow was {m[fcf].display} in FY{fy}, {m[conv].display} of net "
                    "income.",
                    "calculation",
                    "bullish" if _pct(m[conv]) >= 80 else "bearish",
                    metrics=[fcf, conv],
                )
            )

        # Growth
        growth_claims: list[DraftClaim] = []
        if has(growth, prev_growth):
            prior = b.claim(
                f"Revenue growth was {m[prev_growth].display} in FY{fy - 1}.",
                "calculation",
                metrics=[prev_growth],
            )
            latest_claim = summary[0] if summary else None
            slowing = _pct(m[growth]) < _pct(m[prev_growth])
            supports = [prior.claim_id] + ([latest_claim.claim_id] if latest_claim else [])
            growth_claims += [
                prior,
                b.claim(
                    "Revenue growth "
                    + ("slowed" if slowing else "accelerated")
                    + " compared with the prior year.",
                    "interpretation",
                    "bearish" if slowing else "bullish",
                    supports=supports,
                ),
            ]
        ni = f"net_income_growth_fy{fy}"
        if has(ni):
            growth_claims.append(
                b.claim(
                    f"Net income grew {m[ni].display} in FY{fy}."
                    if _pct(m[ni]) >= 0
                    else f"Net income fell {m[ni].display.lstrip('-')} in FY{fy}.",
                    "calculation",
                    "bullish" if _pct(m[ni]) > 5 else "bearish" if _pct(m[ni]) < 0 else "neutral",
                    metrics=[ni],
                )
            )
        if has("revenue_growth_latest_quarter_yoy"):
            q = m["revenue_growth_latest_quarter_yoy"]
            growth_claims.append(
                b.claim(
                    f"In the latest reported quarter ({q.period}), revenue was up {q.display} on "
                    "the same quarter a year earlier.",
                    "calculation",
                    "bullish" if _pct(q) > 0 else "bearish",
                    metrics=["revenue_growth_latest_quarter_yoy"],
                )
            )
        revenue_fact = next(
            (f for f in ctx.facts if f.label == "Revenue" and f.period == f"FY{fy}"), None
        )
        if revenue_fact:
            growth_claims.insert(
                0,
                b.claim(
                    f"Reported revenue for FY{fy} was {revenue_fact.display}.",
                    "fact",
                    evidence=[revenue_fact.evidence_id],
                ),
            )
        if growth_claims:
            sections.append(DraftSection(heading="Growth", claims=growth_claims))

        # Profitability
        prof: list[DraftClaim] = []
        op = f"operating_margin_fy{fy}"
        if has(gross, prev_gross):
            c1 = b.claim(
                f"Gross margin was {m[gross].display} in FY{fy} versus "
                f"{m[prev_gross].display} in FY{fy - 1}.",
                "calculation",
                metrics=[gross, prev_gross],
            )
            change = _pct(m[gross]) - _pct(m[prev_gross])
            verdict = (
                "broadly stable"
                if abs(change) <= 2
                else "expanding"
                if change > 0
                else "compressing"
            )
            prof += [
                c1,
                b.claim(
                    f"Gross margins look {verdict}.",
                    "interpretation",
                    "bearish" if verdict == "compressing" else "neutral",
                    supports=[c1.claim_id],
                ),
            ]
        if has(op):
            prof.append(
                b.claim(
                    f"Operating margin was {m[op].display} in FY{fy}.", "calculation", metrics=[op]
                )
            )
        roe = f"return_on_equity_fy{fy}"
        if has(roe):
            prof.append(
                b.claim(
                    f"Return on year-end equity was {m[roe].display} in FY{fy}.",
                    "calculation",
                    metrics=[roe],
                )
            )
        if prof:
            sections.append(DraftSection(heading="Profitability", claims=prof))

        # Balance sheet
        bs: list[DraftClaim] = []
        de, cd = f"debt_to_equity_fy{fy}", f"cash_to_debt_fy{fy}"
        if has(de):
            low = float(m[de].display.rstrip("x")) < 1
            c = b.claim(
                f"Long-term debt was {m[de].display} equity at the end of FY{fy}.",
                "calculation",
                "bullish" if low else "bearish",
                metrics=[de],
            )
            bs += [
                c,
                b.claim(
                    "Leverage appears " + ("modest." if low else "elevated."),
                    "interpretation",
                    "bullish" if low else "bearish",
                    supports=[c.claim_id],
                ),
            ]
        if has(cd):
            bs.append(
                b.claim(
                    f"Cash covered {m[cd].display} of long-term debt.", "calculation", metrics=[cd]
                )
            )
        if bs:
            sections.append(DraftSection(heading="Cash flow and balance sheet", claims=bs))

    # Market
    mk: list[DraftClaim] = []
    if "price_return_period" in m:
        r = m["price_return_period"]
        mk.append(
            b.claim(
                f"The share price return over {r.period} was {r.display}.",
                "calculation",
                "bullish" if _pct(r) > 0 else "bearish",
                metrics=["price_return_period"],
            )
        )
    if has("volatility_annualized", "max_drawdown"):
        mk.append(
            b.claim(
                f"Annualised volatility was {m['volatility_annualized'].display} with a maximum "
                f"drawdown of {m['max_drawdown'].display}.",
                "calculation",
                "neutral",
                metrics=["volatility_annualized", "max_drawdown"],
            )
        )
    if "pe_ratio" in m:
        mk.append(
            b.claim(
                f"The shares traded at {m['pe_ratio'].display} trailing "
                "fiscal-year diluted earnings.",
                "calculation",
                metrics=["pe_ratio"],
            )
        )
    if mk:
        sections.append(DraftSection(heading="Market performance", claims=mk))

    # Commentary
    if ctx.commentary:
        sections.append(
            DraftSection(
                heading="Management commentary",
                claims=[
                    b.claim(
                        f"Management: {p.text}",
                        "fact",
                        _TONE_STANCE.get(p.tone, "neutral"),
                        evidence=[p.evidence_id],
                    )
                    for p in ctx.commentary[:5]
                ],
            )
        )

    # Risks
    risks = [
        b.claim(f.description, "calculation", "bearish", metrics=f.metric_names)
        for f in ctx.risk_flags
    ]
    if not risks and summary:
        risks.append(
            b.claim(
                "None of FinSight's rule-based risk screens were triggered by the latest data.",
                "interpretation",
                "neutral",
                supports=[c.claim_id for c in summary],
            )
        )
    for gap in ctx.data_gaps[:3]:
        if summary:
            risks.append(
                b.claim(
                    f"Data gap: {gap.rstrip('.')}.",
                    "interpretation",
                    "neutral",
                    supports=[summary[0].claim_id],
                )
            )
    if risks:
        sections.append(DraftSection(heading="Risks and data gaps", claims=risks))
    return MemoDraft(summary=summary, sections=sections)

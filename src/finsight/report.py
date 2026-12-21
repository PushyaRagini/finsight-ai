"""Render a finished research memo as Markdown (for download and the CLI)."""

from __future__ import annotations

from collections.abc import Mapping

from finsight.models import (
    DEMO_BANNER,
    AnalysisResult,
    Claim,
    CriticReport,
    Evidence,
    ResearchMemo,
    Stance,
)

_TYPE_TAG = {"fact": "Fact", "calculation": "Calculation", "interpretation": "Interpretation"}


def _refs(claim: Claim, numbering: dict[str, int]) -> str:
    parts = [f"[{numbering[e]}]" for e in claim.evidence_ids if e in numbering]
    parts += [f"`{m}`" for m in claim.metric_names]
    parts += [f"→{c}" for c in claim.supporting_claim_ids]
    return f" — {' '.join(parts)}" if parts else ""


def _line(claim: Claim, numbering: dict[str, int]) -> str:
    return (
        f"- **{claim.claim_id}** *{_TYPE_TAG[claim.claim_type.value]}*: "
        f"{claim.text}{_refs(claim, numbering)}"
    )


def citation_numbering(
    memo: ResearchMemo, evidence: Mapping[str, Evidence], analysis: AnalysisResult | None
) -> dict[str, int]:
    """Source number for every evidence item the memo relies on: cited directly by a claim,
    or an input to a metric a claim cites. Shared by the Markdown memo and the dashboard."""
    cited = sorted(
        memo.cited_evidence_ids()
        | {
            eid
            for m in (analysis.metrics if analysis else [])
            if m.name in memo.cited_metric_names()
            for eid in m.input_evidence_ids
        }
    )
    return {eid: i + 1 for i, eid in enumerate(e for e in cited if e in evidence)}


def memo_to_markdown(
    memo: ResearchMemo,
    evidence: Mapping[str, Evidence],
    analysis: AnalysisResult | None = None,
    critic_reports: list[CriticReport] | None = None,
    status: str | None = None,
) -> str:
    numbering = citation_numbering(memo, evidence, analysis)
    out = [f"# {memo.company_name} ({memo.ticker}): research memo", ""]
    if memo.is_demo:
        out += [f"> **{DEMO_BANNER}**", ""]
    out += [
        f"_Generated {memo.generated_at:%Y-%m-%d %H:%M} UTC · revision {memo.revision}"
        + (f" · status: {status}" if status else "")
        + "_",
        "",
        "Each line is labelled **Fact** (stated by a cited source), **Calculation** "
        "(computed by FinSight from cited data; metric names in `code`) or "
        "**Interpretation** (analyst judgement, with the claims it builds on).",
        "",
    ]
    out += ["## Summary", *(_line(c, numbering) for c in memo.summary), ""]
    for section in memo.sections:
        out += [f"## {section.heading}", *(_line(c, numbering) for c in section.claims), ""]

    bull, bear = memo.claims_by_stance(Stance.BULLISH), memo.claims_by_stance(Stance.BEARISH)
    out += [
        "## Bullish and bearish findings",
        "",
        "**Bullish**",
        *(f"- {c.text} ({c.claim_id})" for c in bull),
        "",
        "**Bearish**",
        *(f"- {c.text} ({c.claim_id})" for c in bear),
        "",
    ]

    if analysis:
        used = [m for m in analysis.metrics if m.name in memo.cited_metric_names()]
        if used:
            out += [
                "## Calculations used",
                "",
                "| Metric | Value | Formula | Sources |",
                "|---|---|---|---|",
            ]
            from finsight.agents.formatting import display_value

            for m in used:
                src = " ".join(f"[{numbering[e]}]" for e in m.input_evidence_ids if e in numbering)
                out.append(
                    f"| `{m.name}` | {display_value(m.value, m.unit)} | {m.formula} | {src} |"
                )
            out.append("")

    if memo.data_gaps:
        out += ["## Data gaps", *(f"- {g}" for g in memo.data_gaps), ""]
    if critic_reports:
        last = critic_reports[-1]
        rate = last.support_rate
        out += [
            "## Critic verification",
            "",
            f"{len(critic_reports)} review round(s). Final round: "
            f"{len(last.checks) - len(last.failed_checks)}/{len(last.checks)} claims "
            f"verified" + (f" ({rate:.0%})" if rate is not None else "") + ".",
            "",
        ]
        for report in critic_reports[:-1]:
            for check in report.failed_checks:
                out.append(
                    f"- Revision {report.memo_revision}: {check.claim_id} "
                    f"{check.verdict.value}: {check.reason} (fixed in a later revision)"
                    if last.approved
                    else f"- Revision {report.memo_revision}: {check.claim_id} "
                    f"{check.verdict.value}: {check.reason}"
                )
        out.append("")
    out += ["## Sources", ""]
    for eid, n in numbering.items():
        out.append(f"{n}. {evidence[eid].citation_label()}")
    out += ["", "---", f"*{memo.disclaimer}*", ""]
    return "\n".join(out)

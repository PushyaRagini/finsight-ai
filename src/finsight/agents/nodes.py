"""The seven agents, as LangGraph node functions.

Each node takes the shared state and returns only the keys it changes. Agents that touch
external data go through the MCP client; agents that reason go through the LLM provider.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from finsight.agents.critic import check_claims
from finsight.agents.formatting import display_value
from finsight.agents.prompts import (
    COMMENTARY_SYSTEM,
    REVIEW_SYSTEM,
    WRITER_SYSTEM,
    commentary_prompt,
    review_prompt,
    writer_prompt,
)
from finsight.agents.schemas import (
    ClaimReviewBatch,
    CommentaryContext,
    CommentaryExtraction,
    DraftClaim,
    EvidenceView,
    FactView,
    MemoDraft,
    MetricView,
    ReviewContext,
    WriterContext,
)
from finsight.agents.state import ResearchState
from finsight.analysis import analyze
from finsight.config import Settings
from finsight.data.errors import DataSourceError, DataUnavailableError
from finsight.evidence_store import EvidenceStore
from finsight.llm.base import LLMError, LLMProvider
from finsight.logging_config import get_logger
from finsight.mcp_client import ResearchToolClient
from finsight.models import (
    AgentName,
    AgentRun,
    AgentStatus,
    Claim,
    ClaimCheck,
    ClaimType,
    CriticReport,
    MemoSection,
    ResearchMemo,
    SourceType,
    Verdict,
)
from finsight.models.evidence import TICKER_PATTERN

log = get_logger("agents")


@dataclass
class Deps:
    """Everything agents need besides the state (injected, so tests can swap them)."""

    tools: ResearchToolClient
    llm: LLMProvider
    settings: Settings
    price_lookback_days: int = 365


def _run(
    agent: AgentName,
    status: AgentStatus,
    message: str,
    started: datetime,
    evidence_ids: list[str] | None = None,
) -> dict[str, AgentRun]:
    return {
        agent.value: AgentRun(
            agent=agent,
            status=status,
            message=message,
            started_at=started,
            finished_at=datetime.now(UTC),
            evidence_ids=evidence_ids or [],
        )
    }


def _now() -> datetime:
    return datetime.now(UTC)


# --- 1. Supervisor ---------------------------------------------------------------------------
async def supervisor(state: ResearchState, deps: Deps) -> dict[str, Any]:
    """Validates the request, resolves the company, and plans the research fan-out."""
    started = _now()
    ticker = state["ticker"].strip().upper()
    if not re.match(TICKER_PATTERN, ticker):
        msg = f"'{state['ticker']}' is not a valid ticker"
        return {
            "company": None,
            "errors": [msg],
            "agent_runs": _run(AgentName.SUPERVISOR, AgentStatus.FAILED, msg, started),
        }
    try:
        company = await deps.tools.lookup_company(ticker)
    except DataSourceError as exc:
        return {
            "company": None,
            "errors": [exc.message],
            "agent_runs": _run(AgentName.SUPERVISOR, AgentStatus.FAILED, exc.message, started),
        }
    return {
        "ticker": company.ticker,
        "company": company,
        "revision": 0,
        "agent_runs": _run(
            AgentName.SUPERVISOR,
            AgentStatus.SUCCEEDED,
            f"Resolved {company.name}; dispatching SEC, earnings and market research in parallel",
            started,
        ),
    }


def route_after_supervisor(state: ResearchState) -> list[str] | str:
    if not state.get("company"):
        return "finalize"
    return ["sec_research", "earnings", "market_research"]


# --- 2. SEC research -------------------------------------------------------------------------
async def sec_research(state: ResearchState, deps: Deps) -> dict[str, Any]:
    started, ticker = _now(), state["ticker"]
    evidence, gaps, notes = {}, [], []
    filings: list[str] = []
    facts = []
    try:
        for item in await deps.tools.recent_filings(ticker, limit=10):
            evidence[item.evidence_id] = item
            filings.append(item.evidence_id)
        notes.append(f"{len(filings)} filings")
    except DataSourceError as exc:
        gaps.append(f"SEC filings list unavailable: {exc.message}")
    try:
        bundle = await deps.tools.financial_facts(ticker)
        facts = bundle.facts
        evidence.update({e.evidence_id: e for e in bundle.evidence})
        notes.append(f"{len(facts)} XBRL facts")
    except DataSourceError as exc:
        gaps.append(f"SEC financial data unavailable: {exc.message}")
    status = (
        AgentStatus.FAILED
        if not evidence
        else AgentStatus.DEGRADED
        if gaps
        else AgentStatus.SUCCEEDED
    )
    return {
        "evidence": evidence,
        "filings": filings,
        "facts": facts,
        "data_gaps": gaps,
        "agent_runs": _run(
            AgentName.SEC_RESEARCH,
            status,
            ", ".join(notes) or "; ".join(gaps),
            started,
            list(evidence),
        ),
    }


# --- 3. Earnings -----------------------------------------------------------------------------
async def earnings(state: ResearchState, deps: Deps) -> dict[str, Any]:
    started, ticker = _now(), state["ticker"]
    company = state["company"]
    assert company is not None
    try:
        result = await deps.tools.management_commentary(ticker)
    except DataSourceError as exc:
        msg = f"Management commentary unavailable: {exc.message}"
        return {
            "data_gaps": [msg],
            "commentary": [],
            "agent_runs": _run(AgentName.EARNINGS, AgentStatus.DEGRADED, msg, started),
        }
    if not result.available:
        msg = f"No earnings transcript or release available ({result.reason})"
        return {
            "data_gaps": [msg],
            "commentary": [],
            "agent_runs": _run(AgentName.EARNINGS, AgentStatus.DEGRADED, msg, started),
        }

    evidence = {e.evidence_id: e for e in result.evidence}
    usable = [e for e in result.evidence if not e.injection_flags and e.excerpt]
    flagged = len(result.evidence) - len(usable)
    note = f"{len(result.evidence)} passages"
    if flagged:
        note += f", {flagged} excluded (flagged for possible prompt injection)"
    if not usable:
        return {
            "evidence": evidence,
            "commentary": [],
            "agent_runs": _run(
                AgentName.EARNINGS, AgentStatus.DEGRADED, note, started, list(evidence)
            ),
        }
    ctx = CommentaryContext(ticker=ticker, company_name=company.name, passages=usable)
    try:
        extraction = await deps.llm.generate(
            purpose="commentary extraction",
            system=COMMENTARY_SYSTEM,
            prompt=commentary_prompt(ctx),
            schema=CommentaryExtraction,
            context=ctx,
        )
    except LLMError as exc:
        return {
            "evidence": evidence,
            "commentary": [],
            "data_gaps": [f"Commentary extraction failed: {exc}"],
            "agent_runs": _run(
                AgentName.EARNINGS,
                AgentStatus.DEGRADED,
                f"{note}; extraction failed",
                started,
                list(evidence),
            ),
        }
    allowed = {e.evidence_id for e in usable}
    points = [p for p in extraction.points if p.evidence_id in allowed]  # drop invented ids
    return {
        "evidence": evidence,
        "commentary": points,
        "agent_runs": _run(
            AgentName.EARNINGS,
            AgentStatus.SUCCEEDED,
            f"{note}; {len(points)} points extracted",
            started,
            list(evidence),
        ),
    }


# --- 4. Market research ----------------------------------------------------------------------
async def market_research(state: ResearchState, deps: Deps) -> dict[str, Any]:
    started, ticker = _now(), state["ticker"]
    company = state["company"]
    end = datetime.now(UTC).date()
    if company is not None and company.is_demo:
        end = datetime(2026, 12, 18, tzinfo=UTC).date()  # the fixture's last trading day
    try:
        bundle = await deps.tools.daily_prices(
            ticker, end - timedelta(days=deps.price_lookback_days), end
        )
    except DataSourceError as exc:
        status = (
            AgentStatus.DEGRADED if isinstance(exc, DataUnavailableError) else AgentStatus.FAILED
        )
        msg = f"Price history unavailable: {exc.message}"
        return {
            "prices": None,
            "data_gaps": [msg],
            "agent_runs": _run(AgentName.MARKET_RESEARCH, status, msg, started),
        }
    return {
        "prices": bundle.series,
        "evidence": {bundle.evidence.evidence_id: bundle.evidence},
        "agent_runs": _run(
            AgentName.MARKET_RESEARCH,
            AgentStatus.SUCCEEDED,
            f"{len(bundle.series.points)} daily prices",
            started,
            [bundle.evidence.evidence_id],
        ),
    }


# --- 5. Financial analysis -------------------------------------------------------------------
async def financial_analysis(state: ResearchState, deps: Deps) -> dict[str, Any]:
    started = _now()
    facts, prices = state.get("facts") or [], state.get("prices")
    if not facts and prices is None:
        msg = "No financial facts or prices to analyse"
        return {
            "analysis": None,
            "errors": [msg],
            "agent_runs": _run(AgentName.FINANCIAL_ANALYSIS, AgentStatus.FAILED, msg, started),
        }
    result = analyze(state["ticker"], facts, prices)
    computed = sum(1 for m in result.metrics if m.value is not None)
    return {
        "analysis": result,
        "agent_runs": _run(
            AgentName.FINANCIAL_ANALYSIS,
            AgentStatus.SUCCEEDED,
            f"{computed} metrics computed, {len(result.risk_flags)} risk flags",
            started,
        ),
    }


def route_after_analysis(state: ResearchState) -> str:
    return "memo_writer" if state.get("analysis") else "finalize"


# --- 6. Memo writer --------------------------------------------------------------------------
def _writer_context(state: ResearchState) -> WriterContext:
    company, analysis = state["company"], state["analysis"]
    assert company is not None and analysis is not None
    evidence = state.get("evidence") or {}
    latest = sorted({f.fiscal_year for f in state.get("facts") or [] if f.fiscal_period == "FY"})
    key_years = set(latest[-2:])
    facts = [
        FactView(
            label=f.label,
            display=display_value(f.value, f.unit),
            period=f"FY{f.fiscal_year}",
            evidence_id=f.evidence_id,
        )
        for f in state.get("facts") or []
        if f.fiscal_period == "FY" and f.fiscal_year in key_years
    ]
    reports = state.get("critic_reports") or []
    last_report = reports[-1] if reports else None
    feedback: list[str] = []
    if last_report is not None:
        feedback += [
            f"{c.claim_id} ({c.verdict.value}): {c.reason}" for c in last_report.failed_checks
        ]
        feedback += last_report.revision_requests
    return WriterContext(
        ticker=company.ticker,
        company_name=company.name,
        is_demo=company.is_demo,
        metrics=[
            MetricView(
                name=m.name,
                label=m.label,
                display=display_value(m.value, m.unit),
                period=m.period,
                category=m.category,
            )
            for m in analysis.metrics
        ],
        facts=facts,
        risk_flags=analysis.risk_flags,
        evidence=[
            EvidenceView(
                evidence_id=e.evidence_id,
                source_type=e.source_type.value,
                title=e.title,
                form_type=e.form_type,
                filing_date=str(e.filing_date) if e.filing_date else None,
                period=e.fiscal_period,
                flagged=bool(e.injection_flags),
            )
            for e in evidence.values()
        ],
        commentary=state.get("commentary") or [],
        data_gaps=state.get("data_gaps") or [],
        revision=state.get("revision", 0),
        critic_feedback=feedback,
    )


def _to_claim(draft: DraftClaim) -> Claim:
    return Claim(
        claim_id=draft.claim_id,
        text=draft.text,
        claim_type=ClaimType(draft.claim_type),
        stance=draft.stance,
        evidence_ids=draft.evidence_ids,
        metric_names=draft.metric_names,
        supporting_claim_ids=draft.supporting_claim_ids,
    )


def draft_to_memo(draft: MemoDraft, state: ResearchState) -> ResearchMemo:
    """Convert the model's draft into a validated memo. Raises ValueError if invalid."""
    company = state["company"]
    assert company is not None
    return ResearchMemo(
        ticker=company.ticker,
        company_name=company.name,
        is_demo=company.is_demo,
        summary=[_to_claim(c) for c in draft.summary],
        sections=[
            MemoSection(heading=s.heading, claims=[_to_claim(c) for c in s.claims])
            for s in draft.sections
        ],
        data_gaps=list(state.get("data_gaps") or []),
        revision=state.get("revision", 0),
    )


async def memo_writer(state: ResearchState, deps: Deps) -> dict[str, Any]:
    started = _now()
    ctx = _writer_context(state)
    try:
        draft = await deps.llm.generate(
            purpose="memo writing",
            system=WRITER_SYSTEM,
            prompt=writer_prompt(ctx),
            schema=MemoDraft,
            context=ctx,
        )
        memo = draft_to_memo(draft, state)
    except (LLMError, ValueError) as exc:
        msg = f"Memo draft {ctx.revision} failed: {str(exc)[:300]}"
        return {
            "memo": None,
            "errors": [msg],
            "agent_runs": _run(AgentName.MEMO_WRITER, AgentStatus.FAILED, msg, started),
        }
    return {
        "memo": memo,
        "agent_runs": _run(
            AgentName.MEMO_WRITER,
            AgentStatus.SUCCEEDED,
            f"Draft {ctx.revision} with {len(memo.all_claims())} claims",
            started,
        ),
    }


def route_after_writer(state: ResearchState) -> str:
    return "critic" if state.get("memo") else "finalize"


# --- 7. Critic -------------------------------------------------------------------------------
_TEXT_SOURCES = {SourceType.EARNINGS_TRANSCRIPT, SourceType.EARNINGS_RELEASE, SourceType.SEC_FILING}


async def critic(state: ResearchState, deps: Deps) -> dict[str, Any]:
    started = _now()
    memo = state["memo"]
    assert memo is not None
    store = EvidenceStore((state.get("evidence") or {}).values())
    checks, requests = check_claims(memo, store, state.get("analysis"), state.get("facts") or [])
    by_id = {c.claim_id: c for c in checks}

    # Semantic review: do the cited *text* passages really say what the FACT claims say?
    to_review = [
        c
        for c in memo.all_claims()
        if c.claim_type is ClaimType.FACT
        and by_id[c.claim_id].verdict is Verdict.SUPPORTED
        and any(
            (ev := store.get(e)) and ev.source_type in _TEXT_SOURCES and ev.excerpt
            for e in c.evidence_ids
        )
    ]
    note = ""
    if to_review:
        cited = {e for c in to_review for e in c.evidence_ids}
        ctx = ReviewContext(
            claims=to_review, evidence=[ev for e in cited if (ev := store.get(e)) and ev.excerpt]
        )
        try:
            batch = await deps.llm.generate(
                purpose="claim review",
                system=REVIEW_SYSTEM,
                prompt=review_prompt(ctx),
                schema=ClaimReviewBatch,
                context=ctx,
            )
            for review in batch.reviews:
                if review.claim_id in by_id and review.verdict != "supported":
                    by_id[review.claim_id] = ClaimCheck(
                        claim_id=review.claim_id,
                        verdict=Verdict(review.verdict),
                        reason=f"source review: {review.reason}",
                    )
        except LLMError as exc:
            note = f"; semantic review unavailable ({exc})"
            for c in to_review:  # cannot confirm: be conservative
                by_id[c.claim_id] = ClaimCheck(
                    claim_id=c.claim_id,
                    verdict=Verdict.UNSUPPORTED,
                    reason="could not verify against the source text",
                )

    report = CriticReport(
        memo_revision=memo.revision, checks=list(by_id.values()), revision_requests=requests
    )
    failed = len(report.failed_checks)
    status = AgentStatus.SUCCEEDED if report.approved else AgentStatus.DEGRADED
    msg = (
        f"Revision {memo.revision}: {len(report.checks) - failed}/{len(report.checks)} "
        f"claims verified" + (", approved" if report.approved else f", {failed} failed") + note
    )
    return {"critic_reports": [report], "agent_runs": _run(AgentName.CRITIC, status, msg, started)}


def route_after_critic(state: ResearchState, max_revisions: int) -> str:
    report = state["critic_reports"][-1]
    if report.approved:
        return "finalize"
    if state.get("revision", 0) < max_revisions:
        return "revise"
    return "finalize"


async def prepare_revision(state: ResearchState) -> dict[str, Any]:
    return {"revision": state.get("revision", 0) + 1}


# --- Finalize --------------------------------------------------------------------------------
def _drop_claims(memo: ResearchMemo, bad: set[str]) -> tuple[ResearchMemo, set[str]]:
    """Remove failed claims and, transitively, interpretations that depend on them."""
    removed = set(bad)
    changed = True
    while changed:
        changed = False
        for c in memo.all_claims():
            if c.claim_id not in removed and set(c.supporting_claim_ids) & removed:
                removed.add(c.claim_id)
                changed = True
    keep = [c for c in memo.summary if c.claim_id not in removed]
    sections = [
        MemoSection(heading=s.heading, claims=[c for c in s.claims if c.claim_id not in removed])
        for s in memo.sections
    ]
    sections = [s for s in sections if s.claims]
    return memo.model_copy(update={"summary": keep, "sections": sections}), removed


async def finalize(state: ResearchState) -> dict[str, Any]:
    memo = state.get("memo")
    if memo is None:
        return {"status": "failed", "memo": None}
    reports = state.get("critic_reports") or []
    last = reports[-1] if reports else None
    if last is None or last.approved:
        return {"status": "published", "memo": memo, "removed_claims": []}
    final, removed = _drop_claims(memo, {c.claim_id for c in last.failed_checks})
    gaps = list(final.data_gaps)
    gaps.append(
        f"{len(removed)} claim(s) removed because the Critic could not verify them "
        f"after {state.get('revision', 0)} revision(s)."
    )
    final = ResearchMemo.model_validate({**final.model_dump(), "data_gaps": gaps})
    return {"status": "published_with_removals", "memo": final, "removed_claims": sorted(removed)}

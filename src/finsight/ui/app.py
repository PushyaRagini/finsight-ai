"""FinSight AI dashboard.

Run with ``uv run finsight ui`` (or ``uv run streamlit run src/finsight/ui/app.py``).

The page runs the same LangGraph workflow as ``finsight research`` and updates the agent
table as each agent finishes. Results are kept in ``st.session_state`` so that switching
tabs or downloading the memo does not re-run the research.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
from typing import Any

import streamlit as st

from finsight.agents import stream_research
from finsight.config import LLMProvider, get_settings
from finsight.models import DEMO_BANNER, AgentRun, Claim
from finsight.models.evidence import TICKER_PATTERN
from finsight.report import citation_numbering, memo_to_markdown
from finsight.storage import RunStore
from finsight.ui import view

st.set_page_config(page_title="FinSight AI", page_icon="📊", layout="wide")
settings = get_settings()

DISCLAIMER = (
    "Educational research tool. Not investment advice and not a recommendation to buy, "
    "sell or hold any security."
)


# --- sidebar -------------------------------------------------------------------------------
def sidebar() -> tuple[str, bool]:
    with st.sidebar:
        st.header("Research a company")
        default = "DEMO" if settings.demo_mode else ""
        with st.form("search"):
            ticker = st.text_input(
                "Ticker",
                value=default,
                max_chars=10,
                placeholder="e.g. AAPL",
                help="US-listed ticker. In demo mode only DEMO (a fictional company) exists.",
            )
            submitted = st.form_submit_button("Run research", type="primary", width="stretch")
        st.divider()
        st.caption("Configuration")
        mode = "Demo (synthetic data)" if settings.demo_mode else "Live (SEC EDGAR, Stooq)"
        model = {
            LLMProvider.DEMO: "Offline demo writer (no AI model)",
            LLMProvider.ANTHROPIC: f"Claude · {settings.anthropic_model}",
            LLMProvider.OPENAI_COMPATIBLE: (
                f"OpenAI-compatible · {settings.openai_compatible_model}"
            ),
        }[settings.llm_provider]
        st.markdown(
            f"**Data:** {mode}  \n**Writer:** {model}  \n"
            f"**Max revisions:** {settings.max_revision_loops}"
        )
        st.caption(DISCLAIMER)
    return ticker.strip().upper(), submitted


# --- running ---------------------------------------------------------------------------------
async def _run(ticker: str, progress: Any) -> dict[str, Any]:
    runs: dict[str, AgentRun] = {}
    final: dict[str, Any] = {}
    progress.dataframe(view.agent_table(runs, active=True), hide_index=True, width="stretch")
    async for node, update in stream_research(ticker, settings=settings):
        if node == "__final__":
            final = update
            continue
        runs.update(update.get("agent_runs") or {})
        progress.dataframe(view.agent_table(runs, active=True), hide_index=True, width="stretch")
    return final


def run_research(ticker: str) -> None:
    if not re.match(TICKER_PATTERN, ticker):
        st.sidebar.error(f"'{ticker}' doesn't look like a ticker (letters, digits, . or -).")
        return
    with st.status(f"Researching {ticker}…", expanded=True) as status:
        st.write(
            "Supervisor → SEC, Earnings and Market research in parallel → Financial "
            "analysis → Memo writer → Critic"
        )
        progress = st.empty()
        try:
            final = asyncio.run(_run(ticker, progress))
        except Exception as exc:  # show the failure instead of a stack trace
            status.update(label=f"Research failed: {exc}", state="error")
            return
        label = {"published": "complete", "published_with_removals": "complete with removals"}
        status.update(
            label=f"{ticker}: research {label.get(final.get('status', ''), 'failed')}",
            state="complete" if final.get("memo") else "error",
            expanded=False,
        )
    st.session_state["result"] = final
    st.session_state.pop("history_run", None)
    save_run(final)


# --- history ---------------------------------------------------------------------------------
@st.cache_resource
def _store_for(database_url: str, cwd: str) -> RunStore:  # cwd: SQLite paths are relative
    return RunStore(database_url)


def run_store() -> RunStore:
    return _store_for(settings.database_url, os.getcwd())


def save_run(final: dict[str, Any]) -> None:
    if not settings.save_runs:
        return
    memo = final.get("memo")
    markdown = (
        memo_to_markdown(
            memo,
            final.get("evidence") or {},
            final.get("analysis"),
            final.get("critic_reports"),
            final.get("status"),
        )
        if memo
        else None
    )
    try:
        run_store().save(final, markdown, settings)
    except Exception as exc:  # history is a convenience; never break the page for it
        st.sidebar.warning(f"Run history unavailable: {exc}")


def history_sidebar() -> None:
    if not settings.save_runs:
        return
    with st.sidebar:
        st.divider()
        st.caption("Past runs")
        try:
            runs = run_store().recent(limit=15)
        except Exception as exc:
            st.warning(f"Run history unavailable: {exc}")
            return
        if not runs:
            st.caption("None yet.")
            return
        labels = {
            r.run_id: f"{r.ticker} · {r.created_at:%b %d %H:%M} UTC · {r.status.replace('_', ' ')}"
            for r in runs
        }
        choice = st.selectbox(
            "Open a saved memo",
            list(labels),
            format_func=labels.__getitem__,
            index=None,
            placeholder="Choose a run",
        )
        if choice and st.button("Open", width="stretch"):
            st.session_state["history_run"] = choice


def show_saved_run(run_id: str) -> None:
    record = run_store().get(run_id)
    if record is None:
        st.warning("That run is no longer in the history database.")
        return
    st.subheader(f"Saved run: {record.company_name or record.ticker}")
    st.caption(
        f"Run {record.run_id} · {record.created_at:%Y-%m-%d %H:%M} UTC · "
        f"status {record.status} · {record.claims_verified}/{record.claims_total} "
        f"claims verified · writer: {record.model or record.llm_provider}"
    )
    if not record.memo_markdown:
        st.info("This run produced no memo. " + "; ".join(record.errors))
        return
    st.download_button(
        "Download memo (Markdown)",
        record.memo_markdown,
        file_name=f"{record.ticker}_{record.run_id}_memo.md",
        mime="text/markdown",
    )
    st.markdown(record.memo_markdown)


# --- results -------------------------------------------------------------------------------
def claim_line(claim: Claim, numbering: dict[str, int]) -> str:
    refs = [f"[{numbering[e]}]" for e in claim.evidence_ids if e in numbering]
    refs += [f"`{m}`" for m in claim.metric_names]
    tag = claim.claim_type.value.capitalize()
    return f"{claim.text}  \n<small>{claim.claim_id} · *{tag}* {' '.join(refs)}</small>"


def show_results(final: dict[str, Any]) -> None:
    memo = final.get("memo")
    analysis = final.get("analysis")
    evidence = final.get("evidence") or {}
    company = final.get("company")
    reports = final.get("critic_reports") or []

    title = f"{company.name} ({company.ticker})" if company else final.get("ticker", "")
    st.subheader(title)
    kind, text = view.RUN_STATUS_TEXT.get(
        final.get("status", "failed"), view.RUN_STATUS_TEXT["failed"]
    )
    getattr(st, kind)(text)
    for err in final.get("errors") or []:
        st.error(err)

    headlines = view.headline_metrics(analysis)
    if headlines:
        cols = st.columns(len(headlines))
        for col, h in zip(cols, headlines, strict=True):
            col.metric(h.label, h.value, help=f"{h.period}: {h.help}" if h.period else h.help)

    tabs = st.tabs(["Memo", "Metrics & charts", "Bull vs bear", "Citations", "Critic", "Agents"])
    numbering = citation_numbering(memo, evidence, analysis) if memo else {}
    markdown = (
        memo_to_markdown(memo, evidence, analysis, reports, final.get("status")) if memo else ""
    )

    with tabs[0]:
        if memo is None:
            st.info("No memo was produced. See the Agents tab for what went wrong.")
        else:
            c1, c2 = st.columns(2)
            c1.download_button(
                "Download memo (Markdown)",
                markdown,
                file_name=f"{memo.ticker}_memo.md",
                mime="text/markdown",
                width="stretch",
            )
            c2.download_button(
                "Download memo (JSON)",
                json.dumps(memo.model_dump(mode="json"), indent=2),
                file_name=f"{memo.ticker}_memo.json",
                mime="application/json",
                width="stretch",
            )
            st.markdown(markdown)

    with tabs[1]:
        charts = [
            view.price_chart(final.get("prices")),
            view.revenue_chart(final.get("facts") or []),
            view.margin_chart(analysis),
        ]
        shown = [c for c in charts if c is not None]
        if not shown:
            st.info("No chartable data was retrieved.")
        for i in range(0, len(shown), 2):
            chart_cols = st.columns(2)
            for col, fig in zip(chart_cols, shown[i : i + 2], strict=False):
                col.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
        if final.get("prices") is None:
            st.caption("Price data unavailable, so market and valuation metrics show n/a.")
        st.markdown("**All calculated metrics**")
        st.caption(
            "Computed by FinSight from the cited filings, not by an AI model. "
            "Sources refer to the numbers in the Citations tab."
        )
        table = view.metrics_table(analysis, numbering)
        categories = sorted(table["Category"].unique()) if not table.empty else []
        chosen = st.multiselect("Category", categories, default=categories)
        st.dataframe(
            table[table["Category"].isin(chosen)].drop(columns=["Name"]),
            hide_index=True,
            width="stretch",
        )
        risks = view.risk_table(analysis)
        st.markdown("**Risk flags** (rule-based)")
        if risks.empty:
            st.caption("No risk rules fired.")
        else:
            st.dataframe(risks, hide_index=True, width="stretch")

    with tabs[2]:
        bull, bear = view.findings(memo)
        c1, c2 = st.columns(2)
        c1.markdown("#### 🟢 Bullish")
        c2.markdown("#### 🔴 Bearish")
        for col, claims in ((c1, bull), (c2, bear)):
            if not claims:
                col.caption("None in this memo.")
            for claim in claims:
                col.markdown(f"- {claim_line(claim, numbering)}", unsafe_allow_html=True)
        st.caption("Findings are verified claims from the memo, not recommendations.")

    with tabs[3]:
        st.dataframe(
            view.citations_table(memo, evidence, analysis),
            hide_index=True,
            width="stretch",
            column_config={"URL": st.column_config.LinkColumn("URL")},
        )
        flagged = view.excluded_evidence(evidence)
        if flagged:
            with st.expander(
                f"🛡️ {len(flagged)} retrieved passage(s) excluded as possible prompt injection"
            ):
                for ev in flagged:
                    st.markdown(
                        f"**{ev.title}** (`{ev.evidence_id}`): flags "
                        f"{', '.join(ev.injection_flags)}"
                    )
                st.caption(
                    "These passages were never sent to the writer and no claim may cite them."
                )

    with tabs[4]:
        if not reports:
            st.info("The Critic did not run.")
        else:
            st.dataframe(view.critic_rounds(reports), hide_index=True, width="stretch")
            failures = view.critic_failures(reports)
            if failures.empty:
                st.success("Every claim passed on the first draft.")
            else:
                st.markdown("**Claims the Critic rejected**")
                st.dataframe(failures, hide_index=True, width="stretch")
            removed = final.get("removed_claims") or []
            if removed:
                st.warning(f"Removed from the final memo: {', '.join(removed)}")

    with tabs[5]:
        st.dataframe(
            view.agent_table(final.get("agent_runs") or {}), hide_index=True, width="stretch"
        )
        gaps = (final.get("data_gaps") or []) + (list(memo.data_gaps) if memo else [])
        if gaps:
            st.markdown("**Data gaps**")
            for gap in dict.fromkeys(gaps):
                st.markdown(f"- {gap}")


# --- page ----------------------------------------------------------------------------------
st.title("📊 FinSight AI")
st.caption(
    "Multi-agent financial research: every number is computed from cited sources and "
    "checked by a Critic agent."
)
if settings.demo_mode:
    st.info(f"**{DEMO_BANNER}**")

ticker, submitted = sidebar()
if submitted:
    run_research(ticker)
history_sidebar()

result = st.session_state.get("result")
saved = st.session_state.get("history_run")
if saved:
    show_saved_run(saved)
elif result:
    show_results(result)
elif not submitted:
    st.markdown(
        "Enter a ticker in the sidebar and press **Run research**."
        + (" In demo mode, try **DEMO**." if settings.demo_mode else "")
    )

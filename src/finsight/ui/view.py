"""Turn a finished research state into tables and charts for the dashboard.

Everything here is a pure function of the workflow's state: no Streamlit calls, so it is
unit-tested directly. Numbers are shown exactly as the analysis computed them, using the
same ``display_value`` formatting as the memo, so the dashboard and memo never disagree.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import pandas as pd
import plotly.graph_objects as go

from finsight.agents.formatting import display_value
from finsight.models import (
    AgentName,
    AgentRun,
    AgentStatus,
    AnalysisResult,
    Claim,
    CriticReport,
    Evidence,
    FinancialFact,
    PriceSeries,
    ResearchMemo,
    Stance,
)
from finsight.report import citation_numbering

# Categorical slots 1-3 of the validated default palette (blue, orange, aqua).
SERIES = ("#257de0", "#f47230", "#00b894")

AGENT_ORDER = [
    (AgentName.SUPERVISOR, "Supervisor"),
    (AgentName.SEC_RESEARCH, "SEC research"),
    (AgentName.EARNINGS, "Earnings"),
    (AgentName.MARKET_RESEARCH, "Market research"),
    (AgentName.FINANCIAL_ANALYSIS, "Financial analysis"),
    (AgentName.MEMO_WRITER, "Memo writer"),
    (AgentName.CRITIC, "Critic"),
]
STATUS_ICON = {
    AgentStatus.PENDING: "⏳ waiting",
    AgentStatus.RUNNING: "🔄 running",
    AgentStatus.SUCCEEDED: "✅ done",
    AgentStatus.DEGRADED: "⚠️ partial",
    AgentStatus.FAILED: "❌ failed",
    AgentStatus.SKIPPED: "⏭️ skipped",
}
RUN_STATUS_TEXT = {
    "published": ("success", "Published: the Critic verified every claim."),
    "published_with_removals": (
        "warning",
        "Published with removals: claims the Critic could not verify were taken out.",
    ),
    "failed": ("error", "No memo was produced."),
}
CATEGORY_LABEL = {
    "growth": "Growth",
    "profitability": "Profitability",
    "cash_flow": "Cash flow",
    "leverage": "Leverage",
    "market": "Market",
    "valuation": "Valuation",
    "other": "Other",
}


# --- agent progress --------------------------------------------------------------------------
def agent_table(runs: Mapping[str, AgentRun], active: bool = False) -> pd.DataFrame:
    """One row per agent, in workflow order. While a run is ``active``, agents that have
    not reported yet show as waiting."""
    rows = []
    for name, label in AGENT_ORDER:
        run = runs.get(name.value)
        if run is None:
            status = STATUS_ICON[AgentStatus.PENDING] if active else "— not run"
            rows.append({"Agent": label, "Status": status, "Details": ""})
            continue
        seconds = (
            (run.finished_at - run.started_at).total_seconds()
            if run.started_at and run.finished_at
            else None
        )
        details = run.message or ""
        if seconds is not None:
            details += f" ({seconds:.1f} s)"
        rows.append({"Agent": label, "Status": STATUS_ICON[run.status], "Details": details})
    return pd.DataFrame(rows)


# --- headline metrics ------------------------------------------------------------------------
@dataclass(frozen=True)
class Headline:
    label: str
    value: str
    period: str
    help: str


_HEADLINES = [
    ("revenue_growth", "Revenue growth"),
    ("gross_margin", "Gross margin"),
    ("operating_margin", "Operating margin"),
    ("fcf_margin", "FCF margin"),
]
_MARKET_HEADLINES = [
    ("last_close", "Last close"),
    ("price_return_period", "1-yr return"),
    ("pe_ratio", "P/E"),
]


def latest_fiscal_year(analysis: AnalysisResult) -> int | None:
    years = [int(m.group(1)) for x in analysis.metrics if (m := re.search(r"_fy(\d{4})$", x.name))]
    return max(years) if years else None


def headline_metrics(analysis: AnalysisResult | None) -> list[Headline]:
    """The latest fiscal year's key ratios plus market metrics. Missing ones show "n/a"."""
    if analysis is None:
        return []
    fy = latest_fiscal_year(analysis)
    out = []
    for stem, label in _HEADLINES:
        metric = analysis.metric(f"{stem}_fy{fy}") if fy else None
        out.append(_headline(label, metric))
    for name, label in _MARKET_HEADLINES:
        out.append(_headline(label, analysis.metric(name)))
    return out


def _headline(label: str, metric: Any) -> Headline:
    if metric is None:
        return Headline(label, "n/a", "", "not available for this company")
    help_text = metric.formula if metric.value is not None else (metric.note or "")
    return Headline(label, display_value(metric.value, metric.unit), metric.period or "", help_text)


# --- metrics table ---------------------------------------------------------------------------
def metrics_table(analysis: AnalysisResult | None, numbering: Mapping[str, int]) -> pd.DataFrame:
    columns = ["Category", "Metric", "Period", "Value", "Formula", "Sources", "Note", "Name"]
    if analysis is None:
        return pd.DataFrame(columns=columns)
    rows = [
        {
            "Category": CATEGORY_LABEL.get(m.category, m.category),
            "Metric": m.label,
            "Period": m.period or "",
            "Value": display_value(m.value, m.unit),
            "Formula": m.formula,
            "Sources": " ".join(
                f"[{numbering[e]}]" for e in m.input_evidence_ids if e in numbering
            ),
            "Note": m.note or "",
            "Name": m.name,
        }
        for m in analysis.metrics
    ]
    return pd.DataFrame(rows, columns=columns)


def risk_table(analysis: AnalysisResult | None) -> pd.DataFrame:
    columns = ["Severity", "Risk", "Rule", "Based on"]
    if analysis is None:
        return pd.DataFrame(columns=columns)
    return pd.DataFrame(
        [
            {
                "Severity": f.severity.value,
                "Risk": f.description,
                "Rule": f.rule,
                "Based on": ", ".join(f.metric_names),
            }
            for f in analysis.risk_flags
        ],
        columns=columns,
    )


# --- charts ----------------------------------------------------------------------------------
def _style(fig: go.Figure, title: str, y_title: str, tickformat: str | None = None) -> go.Figure:
    fig.update_layout(
        title={"text": title, "x": 0, "xanchor": "left"},
        margin={"l": 8, "r": 8, "t": 48, "b": 8},
        height=340,
        hovermode="x unified",
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.0, "x": 1, "xanchor": "right"},
        bargap=0.35,
        bargroupgap=0.08,
    )
    fig.update_yaxes(title_text=y_title, tickformat=tickformat, zeroline=False)
    fig.update_xaxes(showgrid=False)
    return fig


def price_chart(prices: PriceSeries | None) -> go.Figure | None:
    if prices is None or not prices.points:
        return None
    fig = go.Figure(
        go.Scatter(
            x=[p.day for p in prices.points],
            y=[p.close for p in prices.points],
            mode="lines",
            line={"color": SERIES[0], "width": 2},
            name="Close",
            hovertemplate="%{x|%b %d, %Y}: %{y:$,.2f}<extra></extra>",
        )
    )
    return _style(fig, f"Daily closing price ({prices.currency})", "", "$,.2f")


def annual_fact_series(facts: list[FinancialFact], concept: str) -> dict[int, float]:
    """Reported annual (FY) values for one concept, by fiscal year."""
    return {
        f.fiscal_year: f.value
        for f in sorted(facts, key=lambda f: f.fiscal_year)
        if f.concept == concept and f.fiscal_period == "FY"
    }


def revenue_chart(facts: list[FinancialFact]) -> go.Figure | None:
    revenue = annual_fact_series(facts, "Revenues")
    income = annual_fact_series(facts, "NetIncomeLoss")
    if not revenue:
        return None
    years = sorted(revenue)[-5:]
    # plot in $B or $M so the axis reads "$1.5B", not Plotly's SI "$1.5G"
    scale, suffix = (1e9, "B") if max(abs(v) for v in revenue.values()) >= 1e9 else (1e6, "M")
    fig = go.Figure()
    for i, (name, series) in enumerate([("Revenue", revenue), ("Net income", income)]):
        if not series:
            continue
        ys = [v / scale if (v := series.get(y)) is not None else None for y in years]
        fig.add_bar(
            x=[f"FY{y}" for y in years],
            y=ys,
            name=name,
            marker={"color": SERIES[i], "cornerradius": 4, "line": {"width": 0}},
            hovertemplate=f"{name}: $%{{y:,.2f}}{suffix}<extra></extra>",
        )
    _style(fig, "Reported revenue and net income", "", "$,.1f")
    fig.update_yaxes(ticksuffix=suffix)
    return fig


_MARGINS = [
    ("gross_margin", "Gross margin"),
    ("operating_margin", "Operating margin"),
    ("net_margin", "Net margin"),
]


def margin_chart(analysis: AnalysisResult | None) -> go.Figure | None:
    if analysis is None:
        return None
    fig = go.Figure()
    for i, (stem, label) in enumerate(_MARGINS):
        points = sorted(
            (int(m.group(1)), x.value)
            for x in analysis.metrics
            if (m := re.fullmatch(rf"{stem}_fy(\d{{4}})", x.name)) and x.value is not None
        )
        if not points:
            continue
        fig.add_scatter(
            x=[f"FY{y}" for y, _ in points],
            y=[v for _, v in points],
            name=label,
            mode="lines+markers",
            line={"color": SERIES[i], "width": 2},
            marker={"size": 8, "line": {"width": 2, "color": "white"}},
            hovertemplate=f"{label}: %{{y:.1%}}<extra></extra>",
        )
    if not fig.data:
        return None
    _style(fig, "Margins by fiscal year (calculated)", "", ".0%")
    fig.update_yaxes(rangemode="tozero")  # margins read honestly from a zero baseline
    return fig


# --- findings, citations, critic -------------------------------------------------------------
def findings(memo: ResearchMemo | None) -> tuple[list[Claim], list[Claim]]:
    if memo is None:
        return [], []
    return memo.claims_by_stance(Stance.BULLISH), memo.claims_by_stance(Stance.BEARISH)


def citations_table(
    memo: ResearchMemo | None, evidence: Mapping[str, Evidence], analysis: AnalysisResult | None
) -> pd.DataFrame:
    columns = ["#", "Source", "Type", "Form", "Filed", "Period", "URL", "Evidence id", "Flags"]
    if memo is None:
        return pd.DataFrame(columns=columns)
    numbering = citation_numbering(memo, evidence, analysis)
    rows = []
    for eid, n in numbering.items():
        ev = evidence[eid]
        rows.append(
            {
                "#": n,
                "Source": ("[DEMO] " if ev.is_demo else "") + ev.title,
                "Type": ev.source_type.value.replace("_", " "),
                "Form": ev.form_type or "",
                "Filed": ev.filing_date.isoformat() if ev.filing_date else "",
                "Period": ev.fiscal_period or (ev.period_end.isoformat() if ev.period_end else ""),
                "URL": ev.source_url,
                "Evidence id": eid,
                "Flags": ", ".join(ev.injection_flags),
            }
        )
    return pd.DataFrame(rows, columns=columns)


def excluded_evidence(evidence: Mapping[str, Evidence]) -> list[Evidence]:
    """Retrieved passages that were flagged for possible prompt injection and kept out."""
    return [e for e in evidence.values() if e.injection_flags]


def critic_rounds(reports: list[CriticReport] | None) -> pd.DataFrame:
    columns = ["Draft", "Claims checked", "Verified", "Failed", "Approved"]
    rows = [
        {
            "Draft": r.memo_revision,
            "Claims checked": len(r.checks),
            "Verified": len(r.checks) - len(r.failed_checks),
            "Failed": len(r.failed_checks),
            "Approved": "yes" if r.approved else "no",
        }
        for r in reports or []
    ]
    return pd.DataFrame(rows, columns=columns)


def critic_failures(reports: list[CriticReport] | None) -> pd.DataFrame:
    columns = ["Draft", "Claim", "Verdict", "Reason"]
    rows = [
        {
            "Draft": r.memo_revision,
            "Claim": c.claim_id,
            "Verdict": c.verdict.value.replace("_", " "),
            "Reason": c.reason,
        }
        for r in reports or []
        for c in r.failed_checks
    ]
    return pd.DataFrame(rows, columns=columns)

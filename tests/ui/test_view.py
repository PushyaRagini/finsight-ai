"""Dashboard helpers, tested on a real demo run."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from finsight.agents import run_research
from finsight.config import Settings
from finsight.models import AgentStatus
from finsight.report import citation_numbering
from finsight.ui import view


@pytest.fixture(scope="module")
def final() -> dict[str, Any]:
    return asyncio.run(run_research("DEMO", settings=Settings()))


def test_agent_table_lists_all_agents_in_order(final: dict[str, Any]) -> None:
    table = view.agent_table(final["agent_runs"])
    assert list(table["Agent"]) == [label for _, label in view.AGENT_ORDER]
    assert set(table["Status"]) == {view.STATUS_ICON[AgentStatus.SUCCEEDED]}
    waiting = view.agent_table({}, active=True)
    assert set(waiting["Status"]) == {view.STATUS_ICON[AgentStatus.PENDING]}


def test_headlines_use_latest_fiscal_year(final: dict[str, Any]) -> None:
    heads = {h.label: h for h in view.headline_metrics(final["analysis"])}
    assert heads["Revenue growth"].value == "12.0%"
    assert heads["Revenue growth"].period == "FY2025"
    assert heads["P/E"].value.endswith("x")
    assert view.headline_metrics(None) == []


def test_metrics_table_shows_sources_and_reasons(final: dict[str, Any]) -> None:
    numbering = citation_numbering(final["memo"], final["evidence"], final["analysis"])
    table = view.metrics_table(final["analysis"], numbering)
    assert len(table) == len(final["analysis"].metrics)
    missing = table[table["Value"] == "n/a"]
    assert not missing.empty and (missing["Note"] != "").all()


def test_charts_are_built_from_state(final: dict[str, Any]) -> None:
    price = view.price_chart(final["prices"])
    assert price is not None and len(price.data[0].x) == len(final["prices"].points)
    revenue = view.revenue_chart(final["facts"])
    assert revenue is not None
    assert [t.name for t in revenue.data] == ["Revenue", "Net income"]
    assert revenue.layout.yaxis.ticksuffix == "B"
    margins = view.margin_chart(final["analysis"])
    assert margins is not None and len(margins.data) == 3
    assert view.price_chart(None) is None and view.revenue_chart([]) is None


def test_findings_citations_and_critic(final: dict[str, Any]) -> None:
    bull, bear = view.findings(final["memo"])
    assert bull and bear
    cites = view.citations_table(final["memo"], final["evidence"], final["analysis"])
    assert list(cites["#"]) == list(range(1, len(cites) + 1))
    assert set(cites["Evidence id"]) <= set(final["evidence"])
    assert (cites["Flags"] == "").all()  # flagged passages are never cited
    assert len(view.excluded_evidence(final["evidence"])) == 1
    rounds = view.critic_rounds(final["critic_reports"])
    assert list(rounds["Approved"]) == ["no", "yes"]
    failures = view.critic_failures(final["critic_reports"])
    assert list(failures["Claim"]) == ["C1"]

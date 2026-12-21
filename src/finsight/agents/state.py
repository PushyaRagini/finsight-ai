"""The shared LangGraph state that every agent reads from and writes to.

Fields with a reducer (``Annotated[..., reducer]``) can be updated by several agents running
in parallel; LangGraph merges their updates instead of overwriting them.
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict

from finsight.agents.schemas import CommentaryPoint
from finsight.models import (
    AgentRun,
    AnalysisResult,
    Company,
    CriticReport,
    Evidence,
    FinancialFact,
    PriceSeries,
    ResearchMemo,
)


def merge_dicts(left: dict[str, Any] | None, right: dict[str, Any] | None) -> dict[str, Any]:
    return {**(left or {}), **(right or {})}


class ResearchState(TypedDict, total=False):
    # input
    ticker: str
    run_id: str
    # supervisor
    company: Company | None
    # research agents (run in parallel)
    evidence: Annotated[dict[str, Evidence], merge_dicts]
    filings: list[str]  # evidence ids of filings, newest first
    facts: list[FinancialFact]
    prices: PriceSeries | None
    commentary: list[CommentaryPoint]
    # analysis
    analysis: AnalysisResult | None
    # writer / critic loop
    memo: ResearchMemo | None
    revision: int
    critic_reports: Annotated[list[CriticReport], operator.add]
    # bookkeeping
    agent_runs: Annotated[dict[str, AgentRun], merge_dicts]
    data_gaps: Annotated[list[str], operator.add]
    errors: Annotated[list[str], operator.add]
    status: str  # published | published_with_removals | failed
    removed_claims: list[str]

"""The LangGraph workflow that wires the agents together.

START -> supervisor -+-> sec_research ----+
                     +-> earnings --------+-> financial_analysis -> memo_writer -> critic
                     +-> market_research -+                              ^          |
                                                                         +- revise -+
                                                            (bounded) -> finalize -> END
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from functools import partial
from typing import Any

from langgraph.graph import END, START, StateGraph

from finsight.agents import nodes
from finsight.agents.nodes import Deps
from finsight.agents.state import ResearchState
from finsight.config import Settings, get_settings
from finsight.data import DataSources, build_data_sources
from finsight.llm import LLMProvider, build_llm
from finsight.mcp_client import ResearchToolClient

RESEARCH_AGENTS = ["sec_research", "earnings", "market_research"]


def build_graph(deps: Deps) -> Any:
    g = StateGraph(ResearchState)
    g.add_node("supervisor", partial(nodes.supervisor, deps=deps))
    g.add_node("sec_research", partial(nodes.sec_research, deps=deps))
    g.add_node("earnings", partial(nodes.earnings, deps=deps))
    g.add_node("market_research", partial(nodes.market_research, deps=deps))
    g.add_node("financial_analysis", partial(nodes.financial_analysis, deps=deps))
    g.add_node("memo_writer", partial(nodes.memo_writer, deps=deps))
    g.add_node("critic", partial(nodes.critic, deps=deps))
    g.add_node("prepare_revision", nodes.prepare_revision)
    g.add_node("finalize", nodes.finalize)

    g.add_edge(START, "supervisor")
    g.add_conditional_edges(
        "supervisor", nodes.route_after_supervisor, [*RESEARCH_AGENTS, "finalize"]
    )
    g.add_edge(RESEARCH_AGENTS, "financial_analysis")  # waits for all three
    g.add_conditional_edges(
        "financial_analysis", nodes.route_after_analysis, ["memo_writer", "finalize"]
    )
    g.add_conditional_edges("memo_writer", nodes.route_after_writer, ["critic", "finalize"])
    g.add_conditional_edges(
        "critic",
        partial(nodes.route_after_critic, max_revisions=deps.settings.max_revision_loops),
        {"revise": "prepare_revision", "finalize": "finalize"},
    )
    g.add_edge("prepare_revision", "memo_writer")
    g.add_edge("finalize", END)
    return g.compile()


def initial_state(ticker: str) -> ResearchState:
    return {"ticker": ticker, "run_id": uuid.uuid4().hex[:12], "revision": 0}


async def stream_research(
    ticker: str,
    *,
    settings: Settings | None = None,
    sources: DataSources | None = None,
    llm: LLMProvider | None = None,
    tools: ResearchToolClient | None = None,
) -> AsyncIterator[tuple[str, dict[str, Any]]]:
    """Run the workflow, yielding ``(node_name, state_update)`` as each agent finishes.

    The final yielded item is ``("__final__", full_state)``.
    """
    settings = settings or get_settings()
    client = tools or ResearchToolClient.in_process(sources or build_data_sources(settings))
    deps = Deps(tools=client, llm=llm or build_llm(settings), settings=settings)
    graph = build_graph(deps)
    state: dict[str, Any] = dict(initial_state(ticker))
    async with client:
        async for chunk in graph.astream(initial_state(ticker), stream_mode=["updates", "values"]):
            mode, payload = chunk
            if mode == "values":
                state = payload
            else:
                for node, update in payload.items():
                    yield node, update or {}
    yield "__final__", state


async def run_research(ticker: str, **kwargs: Any) -> dict[str, Any]:
    """Run the whole workflow and return the final state."""
    final: dict[str, Any] = {}
    async for node, payload in stream_research(ticker, **kwargs):
        if node == "__final__":
            final = payload
    return final

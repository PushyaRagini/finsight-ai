"""Multi-agent research workflow (LangGraph).

The graph is imported lazily: ``finsight.llm`` imports ``finsight.agents.schemas``, and the
graph imports ``finsight.llm``, so an eager import here would be circular.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from finsight.agents.graph import build_graph, run_research, stream_research

__all__ = ["build_graph", "run_research", "stream_research"]


def __getattr__(name: str) -> Any:
    if name in __all__:
        from finsight.agents import graph

        return getattr(graph, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

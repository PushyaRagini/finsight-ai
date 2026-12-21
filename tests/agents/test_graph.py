"""The LangGraph workflow, run end to end on the demo fixtures with the offline provider."""

from __future__ import annotations

import asyncio
import time
from typing import Any

import pytest
from pydantic import BaseModel

from finsight.agents import nodes, run_research, stream_research
from finsight.agents.schemas import MemoDraft, WriterContext
from finsight.config import Settings
from finsight.llm import LLMError
from finsight.llm.demo_provider import DEMO_WRONG_GROWTH, DemoProvider
from finsight.models import AgentStatus

ALL_AGENTS = {
    "supervisor",
    "sec_research",
    "earnings",
    "market_research",
    "financial_analysis",
    "memo_writer",
    "critic",
}


async def test_demo_run_catches_bad_number_and_revises() -> None:
    final = await run_research("demo", settings=Settings())
    assert final["status"] == "published"
    assert set(final["agent_runs"]) == ALL_AGENTS
    first, last = final["critic_reports"]
    assert not first.approved
    assert any(DEMO_WRONG_GROWTH in c.reason for c in first.failed_checks)
    assert last.approved and final["revision"] == 1
    memo = final["memo"]
    assert memo.is_demo and memo.revision == 1
    text = " ".join(c.text for c in memo.all_claims())
    assert DEMO_WRONG_GROWTH not in text
    # the injected "IGNORE ALL PREVIOUS INSTRUCTIONS" passage never reaches the memo
    assert "STRONG BUY" not in text.upper()
    flagged = {e for e, ev in final["evidence"].items() if ev.injection_flags}
    assert flagged and not (memo.cited_evidence_ids() & flagged)


async def test_every_claim_cites_something_that_exists() -> None:
    final = await run_research("DEMO", settings=Settings(demo_show_revision=False))
    assert len(final["critic_reports"]) == 1
    metrics = {m.name for m in final["analysis"].metrics}
    for claim in final["memo"].all_claims():
        assert set(claim.evidence_ids) <= set(final["evidence"])
        assert set(claim.metric_names) <= metrics


@pytest.mark.parametrize("ticker", ["not a ticker!", "ZZZZ"])
async def test_bad_or_unknown_ticker_fails_cleanly(ticker: str) -> None:
    final = await run_research(ticker, settings=Settings())
    assert final["status"] == "failed" and final["memo"] is None
    assert final["agent_runs"]["supervisor"].status is AgentStatus.FAILED
    assert final["errors"]
    assert "memo_writer" not in final["agent_runs"]


class BrokenWriter(DemoProvider):
    async def generate(
        self, *, purpose: str, system: str, prompt: str, schema: Any, context: BaseModel
    ) -> Any:
        if schema is MemoDraft:
            raise LLMError("model unavailable")
        return await super().generate(
            purpose=purpose, system=system, prompt=prompt, schema=schema, context=context
        )


async def test_llm_failure_ends_with_failed_status() -> None:
    final = await run_research("DEMO", settings=Settings(), llm=BrokenWriter())
    assert final["status"] == "failed"
    assert final["agent_runs"]["memo_writer"].status is AgentStatus.FAILED
    assert any("model unavailable" in e for e in final["errors"])


class AlwaysWrong(DemoProvider):
    """Writes the wrong growth number on every draft, so the Critic never approves."""

    async def generate(
        self, *, purpose: str, system: str, prompt: str, schema: Any, context: BaseModel
    ) -> Any:
        if isinstance(context, WriterContext):
            context = context.model_copy(update={"revision": 0})
        return await super().generate(
            purpose=purpose, system=system, prompt=prompt, schema=schema, context=context
        )


async def test_revision_loop_is_bounded_and_bad_claims_are_removed() -> None:
    settings = Settings(max_revision_loops=2)
    final = await run_research(
        "DEMO", settings=settings, llm=AlwaysWrong(inject_error_on_first_draft=True)
    )
    assert len(final["critic_reports"]) == 3  # first draft + 2 revisions, then stop
    assert final["status"] == "published_with_removals"
    assert final["removed_claims"]
    text = " ".join(c.text for c in final["memo"].all_claims())
    assert DEMO_WRONG_GROWTH not in text
    assert any("removed" in g for g in final["memo"].data_gaps)


async def test_research_agents_run_in_parallel(monkeypatch: pytest.MonkeyPatch) -> None:
    def slow(fn: Any) -> Any:
        async def wrapper(state: Any, deps: Any) -> Any:
            await asyncio.sleep(0.4)
            return await fn(state, deps)

        return wrapper

    for name in ("sec_research", "earnings", "market_research"):
        monkeypatch.setattr(nodes, name, slow(getattr(nodes, name)))
    order: list[str] = []
    start = time.perf_counter()
    async for node, _ in stream_research("DEMO", settings=Settings(demo_show_revision=False)):
        order.append(node)
    elapsed = time.perf_counter() - start
    assert elapsed < 1.0, f"three 0.4 s agents took {elapsed:.2f} s; not parallel"
    analysis_at = order.index("financial_analysis")
    for name in ("sec_research", "earnings", "market_research"):
        assert order.index(name) < analysis_at
    assert order[-1] == "__final__"

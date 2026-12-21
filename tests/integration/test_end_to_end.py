"""The whole workflow with the MCP servers running as real subprocesses over stdio."""

from __future__ import annotations

from pathlib import Path

import pytest

from finsight.agents import run_research
from finsight.config import Settings
from finsight.mcp_client import ResearchToolClient
from finsight.report import memo_to_markdown

pytestmark = pytest.mark.integration


async def test_research_over_stdio_mcp(tmp_path: Path) -> None:
    final = await run_research(
        "DEMO", settings=Settings(), tools=ResearchToolClient.stdio(cwd=tmp_path)
    )
    assert final["status"] == "published"
    memo = final["memo"]
    assert memo.is_demo and memo.all_claims()
    assert memo.cited_evidence_ids() <= set(final["evidence"])
    flagged = {e for e, ev in final["evidence"].items() if ev.injection_flags}
    assert flagged and not (memo.cited_evidence_ids() & flagged)
    md = memo_to_markdown(
        memo, final["evidence"], final["analysis"], final["critic_reports"], final["status"]
    )
    assert "## Sources" in md

"""The eval suite itself: it passes on the current pipeline, and it fails when it should."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from finsight.agents import critic as critic_module
from finsight.config import Settings
from finsight.evals import critic as critic_eval
from finsight.evals.runner import EvalReport, run_evals, write_report


@pytest.fixture(scope="module")
def report() -> EvalReport:
    return asyncio.run(run_evals(Settings()))


def test_suite_passes_with_full_coverage(report: EvalReport) -> None:
    assert report.passed
    assert report.critic_recall == 1.0 and report.critic_false_positives == 0
    assert {c.mutation for c in report.targeted} == {
        m.name for m in critic_eval.MUTATIONS if not m.blind_spot
    }
    assert all(c.trials > 0 for c in report.critic)
    assert {s.name for s in report.scenarios} == {
        "normal",
        "stubborn_writer",
        "no_transcript",
        "market_outage",
        "unknown_ticker",
        "invalid_ticker",
    }


def test_scenarios_degrade_as_designed(report: EvalReport) -> None:
    by_name = {s.name: s for s in report.scenarios}
    assert by_name["stubborn_writer"].status == "published_with_removals"
    assert by_name["stubborn_writer"].review_rounds == 3
    assert any(
        "commentary" in g.lower() or "transcript" in g.lower()
        for g in by_name["no_transcript"].data_gaps
    )
    assert any(
        "price" in g.lower() or "market" in g.lower() for g in by_name["market_outage"].data_gaps
    )
    assert by_name["unknown_ticker"].claims == 0


def test_blind_spot_is_reported_honestly(report: EvalReport) -> None:
    [flip] = [c for c in report.critic if c.blind_spot]
    assert flip.trials > 0 and flip.caught == 0  # if this starts passing, update the docs
    assert "Known blind spots" in report.to_markdown()


def test_eval_detects_a_broken_critic(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sanity check on the eval: a Critic that approves everything must score badly."""
    final = asyncio.run(_baseline())

    real = critic_module.check_claims
    calls = 0

    def approve_after_baseline(memo, store, analysis, facts):  # type: ignore[no-untyped-def]
        nonlocal calls
        calls += 1
        if calls == 1:  # the baseline check must still see a clean memo
            return real(memo, store, analysis, facts)
        return [], []  # then approve everything without looking

    monkeypatch.setattr(critic_eval, "check_claims", approve_after_baseline)
    results = critic_eval.evaluate_critic(final)
    assert all(r.caught == 0 for r in results if r.trials)


async def _baseline() -> dict:  # type: ignore[type-arg]
    from finsight.agents import run_research

    return await run_research("DEMO", settings=Settings())


def test_report_files(report: EvalReport, tmp_path: Path) -> None:
    md, js = write_report(report, tmp_path / "out")
    assert md.read_text().startswith("# FinSight AI evaluation report")
    data = json.loads(js.read_text())
    assert data["passed"] is True and data["critic_recall"] == 1.0

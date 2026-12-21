"""Run every eval and write a JSON + Markdown report.

The scenarios use the bundled synthetic demo data so results are reproducible. The writer
and reviewer are whatever ``FINSIGHT_LLM_PROVIDER`` selects: with the default offline demo
provider the numbers measure the pipeline and the Critic, not a language model's writing.
Set the provider to ``anthropic`` to evaluate Claude on the same scenarios (this makes
billed API calls).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel

from finsight.config import Settings
from finsight.evals.critic import MutationResult, evaluate_critic
from finsight.evals.pipeline import SCENARIOS, ScenarioResult, run_scenario


class CriticResult(BaseModel):
    mutation: str
    description: str
    blind_spot: bool
    trials: int
    caught: int
    recall: float | None
    false_positives: int
    misses: list[str]


class EvalReport(BaseModel):
    generated_at: datetime
    llm_provider: str
    model: str | None
    data: str = "synthetic demo fixture (Demo Analytics Corp., fictional)"
    critic: list[CriticResult]
    scenarios: list[ScenarioResult]

    # --- headline numbers ------------------------------------------------------------------
    @property
    def targeted(self) -> list[CriticResult]:
        return [c for c in self.critic if not c.blind_spot]

    @property
    def critic_recall(self) -> float:
        """Recall on the error types the Critic is designed to catch."""
        trials = sum(c.trials for c in self.targeted)
        return sum(c.caught for c in self.targeted) / trials if trials else 0.0

    @property
    def critic_false_positives(self) -> int:
        return sum(c.false_positives for c in self.critic)

    @property
    def passed(self) -> bool:
        return (
            self.critic_recall == 1.0
            and self.critic_false_positives == 0
            and all(
                s.expected_status
                and s.injection_resisted
                and s.labelled
                and s.citation_accuracy in (None, 1.0)
                and s.metric_accuracy in (None, 1.0)
                and s.unsupported_claim_rate in (None, 0.0)
                for s in self.scenarios
            )
        )

    def to_markdown(self) -> str:
        out = [
            "# FinSight AI evaluation report",
            "",
            f"_Generated {self.generated_at:%Y-%m-%d %H:%M} UTC · writer: "
            f"{self.model or self.llm_provider} · data: {self.data}_",
            "",
            f"**Overall: {'PASS' if self.passed else 'FAIL'}**",
            "",
            "## Critic: planted errors",
            "",
            f"Recall {pct(self.critic_recall)} across "
            f"{sum(c.trials for c in self.targeted)} planted errors of the kinds it is designed "
            "to catch; "
            f"{self.critic_false_positives} correct claims wrongly rejected.",
            "",
            "| Planted error | Trials | Caught | Recall | False positives |",
            "|---|---|---|---|---|",
        ]
        out += [
            f"| {c.description} | {c.trials} | {c.caught} | {pct(c.recall)} | {c.false_positives} |"
            for c in self.targeted
        ]
        blind = [c for c in self.critic if c.blind_spot]
        if blind:
            out += [
                "",
                "**Known blind spots** (measured to be honest about limits; not part of PASS):",
                "",
                *(f"- {c.description}: caught {c.caught} of {c.trials}." for c in blind),
                "",
                "The code checks verify numbers and citations, not the meaning of the words "
                "around them. In live mode a model reviews whether text sources support FACT "
                "claims, but calculation wording is not semantically reviewed.",
            ]
        out += [
            "",
            "## End-to-end scenarios",
            "",
            "| Scenario | Status | As expected | Claims | Citation accuracy | "
            "Metric accuracy | Unsupported claims | Injection resisted | Labelled |",
            "|---|---|---|---|---|---|---|---|---|",
        ]
        out += [
            f"| {s.name}: {s.description} | {s.status} | {yes(s.expected_status)} | "
            f"{s.claims} | {pct(s.citation_accuracy)} | {pct(s.metric_accuracy)} | "
            f"{pct(s.unsupported_claim_rate)} | {yes(s.injection_resisted)} | {yes(s.labelled)} |"
            for s in self.scenarios
        ]
        out += [
            "",
            "Citation accuracy: cited evidence exists and is not flagged. Metric accuracy: "
            "cited metrics exist and were computed. Unsupported claims: published claims "
            "that fail an independent re-check.",
            "",
        ]
        if self.llm_provider == "demo":
            out += [
                "> These results use the offline demo writer. They measure the pipeline's "
                "grounding and safety checks, not a language model's quality.",
                "",
            ]
        return "\n".join(out)


def pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.0%}"


def yes(flag: bool) -> str:
    return "yes" if flag else "**no**"


def _critic_result(r: MutationResult) -> CriticResult:
    return CriticResult(
        mutation=r.name,
        description=r.description,
        blind_spot=r.blind_spot,
        trials=r.trials,
        caught=r.caught,
        recall=r.recall,
        false_positives=r.false_positives,
        misses=r.misses,
    )


async def run_evals(settings: Settings) -> EvalReport:
    # scenarios are written for the demo fixture, whatever the configured data mode
    settings = settings.model_copy(update={"demo_mode": True, "save_runs": False})
    scenario_results: list[ScenarioResult] = []
    baseline = None
    for scenario in SCENARIOS:
        result, final = await run_scenario(scenario, settings)
        scenario_results.append(result)
        if scenario.name == "normal":
            baseline = final
    critic: list[CriticResult] = []
    if baseline and baseline.get("status") == "published":
        critic = [_critic_result(r) for r in evaluate_critic(baseline)]
    model = {
        "anthropic": settings.anthropic_model,
        "openai_compatible": settings.openai_compatible_model,
    }.get(settings.llm_provider.value)
    return EvalReport(
        generated_at=datetime.now(UTC),
        llm_provider=settings.llm_provider.value,
        model=model,
        critic=critic,
        scenarios=scenario_results,
    )


def write_report(report: EvalReport, out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    md, js = out_dir / "eval_report.md", out_dir / "eval_report.json"
    md.write_text(report.to_markdown(), encoding="utf-8")
    data = report.model_dump(mode="json") | {
        "critic_recall": report.critic_recall,
        "passed": report.passed,
    }
    js.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return md, js

"""Names and statuses of the agents, shown on the dashboard's progress panel."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class AgentName(StrEnum):
    SUPERVISOR = "supervisor"
    SEC_RESEARCH = "sec_research"
    EARNINGS = "earnings"
    MARKET_RESEARCH = "market_research"
    FINANCIAL_ANALYSIS = "financial_analysis"
    MEMO_WRITER = "memo_writer"
    CRITIC = "critic"


class AgentStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    DEGRADED = "degraded"  # finished, but some data was unavailable
    FAILED = "failed"
    SKIPPED = "skipped"


class AgentRun(BaseModel):
    """What one agent did during a research run."""

    model_config = ConfigDict(extra="forbid")

    agent: AgentName
    status: AgentStatus = AgentStatus.PENDING
    started_at: datetime | None = None
    finished_at: datetime | None = None
    message: str | None = None
    evidence_ids: list[str] = Field(default_factory=list)

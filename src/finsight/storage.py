"""Research run history in a SQL database (SQLite by default, PostgreSQL optional).

One row per research run: the ticker, status, Critic summary, and the finished memo as
Markdown and JSON, so past memos can be listed and downloaded again without re-running.

The schema is created with ``create_all`` on first use. That is enough for one table;
a project with evolving schemas would add Alembic migrations.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel
from sqlalchemy import Boolean, DateTime, Integer, String, Text, create_engine, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from finsight.config import Settings
from finsight.logging_config import get_logger

log = get_logger("storage")


class Base(DeclarativeBase):
    pass


class ResearchRunRow(Base):
    __tablename__ = "research_runs"

    run_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    ticker: Mapped[str] = mapped_column(String(16), index=True)
    company_name: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(32))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    llm_provider: Mapped[str] = mapped_column(String(32))
    model: Mapped[str | None] = mapped_column(String(100))
    review_rounds: Mapped[int] = mapped_column(Integer, default=0)
    claims_total: Mapped[int] = mapped_column(Integer, default=0)
    claims_verified: Mapped[int] = mapped_column(Integer, default=0)
    claims_removed: Mapped[int] = mapped_column(Integer, default=0)
    memo_markdown: Mapped[str | None] = mapped_column(Text)
    memo_json: Mapped[str | None] = mapped_column(Text)
    errors: Mapped[str | None] = mapped_column(Text)


class RunSummary(BaseModel):
    run_id: str
    created_at: datetime
    ticker: str
    company_name: str | None
    status: str
    is_demo: bool
    llm_provider: str
    model: str | None
    review_rounds: int
    claims_total: int
    claims_verified: int
    claims_removed: int


class RunRecord(RunSummary):
    memo_markdown: str | None
    memo_json: dict[str, Any] | None
    errors: list[str]


def normalize_url(url: str) -> str:
    """Use the psycopg 3 driver for plain ``postgresql://`` URLs."""
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url.removeprefix("postgresql://")
    return url


def _summary(row: ResearchRunRow) -> dict[str, Any]:
    created = row.created_at
    if created.tzinfo is None:  # SQLite drops the timezone; we always store UTC
        created = created.replace(tzinfo=UTC)
    return {
        "run_id": row.run_id,
        "created_at": created,
        "ticker": row.ticker,
        "company_name": row.company_name,
        "status": row.status,
        "is_demo": row.is_demo,
        "llm_provider": row.llm_provider,
        "model": row.model,
        "review_rounds": row.review_rounds,
        "claims_total": row.claims_total,
        "claims_verified": row.claims_verified,
        "claims_removed": row.claims_removed,
    }


class RunStore:
    def __init__(self, database_url: str) -> None:
        url = normalize_url(database_url)
        if url.startswith("sqlite:///") and url != "sqlite:///:memory:":
            Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
        self.engine: Engine = create_engine(url, pool_pre_ping=True)
        Base.metadata.create_all(self.engine)

    @classmethod
    def from_settings(cls, settings: Settings) -> RunStore:
        return cls(settings.database_url)

    def save(self, final: dict[str, Any], markdown: str | None, settings: Settings) -> str:
        """Store a finished run (the workflow's final state). Returns the run id."""
        memo = final.get("memo")
        company = final.get("company")
        reports = final.get("critic_reports") or []
        last = reports[-1] if reports else None
        model = {
            "anthropic": settings.anthropic_model,
            "openai_compatible": settings.openai_compatible_model,
        }.get(settings.llm_provider.value)
        row = ResearchRunRow(
            run_id=str(final.get("run_id") or datetime.now(UTC).strftime("%Y%m%d%H%M%S%f")),
            created_at=datetime.now(UTC),
            ticker=str(final.get("ticker", ""))[:16],
            company_name=company.name if company else None,
            status=str(final.get("status", "failed")),
            is_demo=bool(company.is_demo) if company else settings.demo_mode,
            llm_provider=settings.llm_provider.value,
            model=model,
            review_rounds=len(reports),
            claims_total=len(memo.all_claims()) if memo else 0,
            claims_verified=(len(last.checks) - len(last.failed_checks)) if last else 0,
            claims_removed=len(final.get("removed_claims") or []),
            memo_markdown=markdown,
            memo_json=json.dumps(memo.model_dump(mode="json")) if memo else None,
            errors=json.dumps(list(final.get("errors") or [])),
        )
        with Session(self.engine) as session, session.begin():
            session.merge(row)
        log.info("saved run %s (%s, %s)", row.run_id, row.ticker, row.status)
        return row.run_id

    def recent(self, limit: int = 20, ticker: str | None = None) -> list[RunSummary]:
        stmt = select(ResearchRunRow).order_by(ResearchRunRow.created_at.desc()).limit(limit)
        if ticker:
            stmt = stmt.where(ResearchRunRow.ticker == ticker.upper())
        with Session(self.engine) as session:
            return [RunSummary(**_summary(r)) for r in session.scalars(stmt)]

    def get(self, run_id: str) -> RunRecord | None:
        with Session(self.engine) as session:
            row = session.get(ResearchRunRow, run_id)
            if row is None:
                return None
            return RunRecord(
                **_summary(row),
                memo_markdown=row.memo_markdown,
                memo_json=json.loads(row.memo_json) if row.memo_json else None,
                errors=json.loads(row.errors) if row.errors else [],
            )

    def close(self) -> None:
        self.engine.dispose()

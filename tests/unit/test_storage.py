"""Run history storage. SQLite always; PostgreSQL when TEST_POSTGRES_URL is set (CI)."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Any

import pytest

from finsight.agents import run_research
from finsight.config import Settings
from finsight.storage import RunStore, normalize_url


@pytest.fixture(scope="module")
def final() -> dict[str, Any]:
    return asyncio.run(run_research("DEMO", settings=Settings()))


def _roundtrip(store: RunStore, final: dict[str, Any]) -> None:
    settings = Settings()
    run_id = store.save(final, "# memo", settings)
    record = store.get(run_id)
    assert record is not None
    assert (record.ticker, record.status, record.is_demo) == ("DEMO", "published", True)
    assert record.claims_verified == record.claims_total == len(final["memo"].all_claims())
    assert record.review_rounds == 2
    assert record.memo_markdown == "# memo"
    assert record.memo_json is not None and record.memo_json["ticker"] == "DEMO"
    assert record.created_at.tzinfo is not None
    assert [r.run_id for r in store.recent(ticker="demo")] == [run_id]
    store.save(final, "# memo v2", settings)  # same run id: updated, not duplicated
    assert len(store.recent()) == 1 and store.get(run_id).memo_markdown == "# memo v2"  # type: ignore[union-attr]
    assert store.get("missing") is None


def test_sqlite_roundtrip(tmp_path: Path, final: dict[str, Any]) -> None:
    store = RunStore(f"sqlite:///{tmp_path}/sub/dir/runs.db")  # creates the folder
    _roundtrip(store, final)
    store.close()


def test_failed_run_is_saved(tmp_path: Path) -> None:
    failed = asyncio.run(run_research("ZZZZ", settings=Settings()))
    store = RunStore(f"sqlite:///{tmp_path}/runs.db")
    record = store.get(store.save(failed, None, Settings()))
    assert record is not None and record.status == "failed" and record.errors
    assert record.memo_markdown is None


def test_postgres_urls_use_psycopg3() -> None:
    assert normalize_url("postgresql://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert normalize_url("sqlite:///x.db") == "sqlite:///x.db"


@pytest.mark.integration
@pytest.mark.skipif(not os.environ.get("TEST_POSTGRES_URL"), reason="TEST_POSTGRES_URL not set")
def test_postgres_roundtrip(final: dict[str, Any]) -> None:
    store = RunStore(os.environ["TEST_POSTGRES_URL"])
    with store.engine.begin() as conn:  # start from an empty table
        conn.exec_driver_sql("DELETE FROM research_runs")
    _roundtrip(store, final)
    store.close()

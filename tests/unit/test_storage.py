"""Run history storage (SQLite)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from finsight.agents import run_research
from finsight.config import Settings
from finsight.storage import RunStore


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

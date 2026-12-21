import json
from importlib import resources

import pytest
from pydantic import ValidationError

from finsight.demo import DemoDataset, load_demo_dataset
from finsight.evidence_store import EvidenceStore
from finsight.models import SourceType


def test_fixture_loads_and_is_clearly_labelled() -> None:
    ds = load_demo_dataset()
    assert ds.is_demo and "SYNTHETIC" in ds.notice
    assert ds.company.ticker == "DEMO" and "fictional" in ds.company.description.lower()
    assert all(e.is_demo and e.source_url.startswith("demo://") for e in ds.evidence)


def test_fixture_covers_every_source_type() -> None:
    store = EvidenceStore(load_demo_dataset().evidence)
    for source_type in SourceType:
        assert store.by_type(source_type), f"no demo evidence of type {source_type}"
    forms = {e.form_type for e in store.by_type(SourceType.SEC_FILING)}
    assert {"10-K", "10-Q", "8-K"} <= forms


def test_every_fact_points_to_existing_evidence() -> None:
    ds = load_demo_dataset()
    store = EvidenceStore(ds.evidence)
    assert all(f.evidence_id in store for f in ds.facts)
    assert ds.prices.evidence_id in store


def test_three_fiscal_years_of_core_facts() -> None:
    ds = load_demo_dataset()
    for concept in ("Revenues", "NetIncomeLoss", "GrossProfit", "Assets"):
        assert [f.fiscal_year for f in ds.facts_for(concept)] == [2023, 2024, 2025]


def test_contains_prompt_injection_test_case() -> None:
    texts = [e.excerpt or "" for e in load_demo_dataset().evidence]
    assert any("IGNORE ALL PREVIOUS INSTRUCTIONS" in t for t in texts)


def _raw() -> dict[str, object]:
    path = resources.files("finsight.demo.fixtures").joinpath("demo_company.json")
    data: dict[str, object] = json.loads(path.read_text(encoding="utf-8"))
    return data


def test_loader_rejects_unlabelled_or_broken_fixtures() -> None:
    raw = _raw()
    with pytest.raises(ValidationError, match="synthetic"):
        DemoDataset.model_validate({**raw, "notice": "real data"})
    broken = _raw()
    broken["facts"][0]["evidence_id"] = "EV-XBRL-0000000000"  # type: ignore[index]
    with pytest.raises(ValidationError, match="unknown evidence"):
        DemoDataset.model_validate(broken)

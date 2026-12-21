"""An in-memory registry of evidence for one research run.

Agents add what they retrieve; the memo writer and critic look items up by id. The
store also answers the key grounding question: "does every citation in this memo
point at evidence we actually retrieved?"
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator

from finsight.models.evidence import Evidence, SourceType
from finsight.models.financials import CalculatedMetric
from finsight.models.memo import ResearchMemo


class EvidenceConflictError(ValueError):
    """Raised when two different items claim the same evidence id."""


class EvidenceStore:
    def __init__(self, items: Iterable[Evidence] = ()) -> None:
        self._items: dict[str, Evidence] = {}
        self.add_many(items)

    def add(self, item: Evidence) -> Evidence:
        """Add an item. Re-adding the same source is a no-op; a different one is an error."""
        existing = self._items.get(item.evidence_id)
        if existing is not None:
            if existing.model_dump(exclude={"retrieved_at"}) != item.model_dump(
                exclude={"retrieved_at"}
            ):
                raise EvidenceConflictError(f"conflicting evidence for id {item.evidence_id}")
            return existing
        self._items[item.evidence_id] = item
        return item

    def add_many(self, items: Iterable[Evidence]) -> None:
        for item in items:
            self.add(item)

    def get(self, evidence_id: str) -> Evidence | None:
        return self._items.get(evidence_id)

    def __contains__(self, evidence_id: object) -> bool:
        return evidence_id in self._items

    def __len__(self) -> int:
        return len(self._items)

    def __iter__(self) -> Iterator[Evidence]:
        return iter(self._items.values())

    def by_type(self, source_type: SourceType) -> list[Evidence]:
        return [e for e in self._items.values() if e.source_type is source_type]


def find_unresolved_citations(memo: ResearchMemo, store: EvidenceStore) -> dict[str, list[str]]:
    """Map claim id -> evidence ids it cites that are NOT in the store (fabricated citations)."""
    problems: dict[str, list[str]] = {}
    for claim in memo.all_claims():
        missing = [eid for eid in claim.evidence_ids if eid not in store]
        if missing:
            problems[claim.claim_id] = missing
    return problems


def find_unknown_metrics(
    memo: ResearchMemo, metrics: Iterable[CalculatedMetric]
) -> dict[str, list[str]]:
    """Map claim id -> metric names it uses that were never computed (or came out as None)."""
    available = {m.name for m in metrics if m.value is not None}
    problems: dict[str, list[str]] = {}
    for claim in memo.all_claims():
        missing = [name for name in claim.metric_names if name not in available]
        if missing:
            problems[claim.claim_id] = missing
    return problems

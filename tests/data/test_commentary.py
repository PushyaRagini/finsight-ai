import json
from pathlib import Path

import httpx

from finsight.data.base import CommentaryResult
from finsight.data.commentary import (
    ChainedCommentarySource,
    LocalTranscriptSource,
    SecEarningsReleaseSource,
    html_to_text,
    split_passages,
)
from finsight.data.http import HttpClient
from finsight.data.sec import SecEdgarClient
from finsight.models import Company, SourceType
from tests.data import fakes

COMPANY = Company(ticker="FAKE", name="Fake Corp", cik="0001234567")


def test_html_to_text_strips_markup_scripts_and_sgml_header() -> None:
    text = html_to_text(fakes.EX991_HTML)
    assert text.splitlines()[0] == "Exhibit 99.1"
    assert "Revenue was $270 million." in text
    assert "alert" not in text and "color:red" not in text and "EX-99.1" not in text


def test_split_passages_respects_limits() -> None:
    text = "\n".join(f"para {i} " + "x" * 40 for i in range(50))
    passages = split_passages(text, max_chars=200, limit=5)
    assert len(passages) == 5 and all(len(p) <= 200 for p in passages)
    assert split_passages("y" * 450, max_chars=200) == ["y" * 200, "y" * 200, "y" * 50]


def _write_transcript(folder: Path, name: str, **overrides: object) -> None:
    data = {
        "ticker": "FAKE",
        "title": "Q3 call",
        "event_date": "2026-10-30",
        "source_url": "https://ir.example.com/q3",
        "publisher": "Fake Corp IR",
        "turns": [{"speaker": "Ann", "role": "CEO", "text": "Demand was strong."}],
    }
    data.update(overrides)
    (folder / name).write_text(json.dumps(data))


def test_local_transcripts_pick_latest_and_skip_invalid(tmp_path: Path) -> None:
    folder = tmp_path / "FAKE"
    folder.mkdir()
    _write_transcript(folder, "q2.json", title="Q2 call", event_date="2026-07-30")
    _write_transcript(folder, "q3.json")
    _write_transcript(folder, "bad.json", source_url="http://insecure")  # rejected
    result = LocalTranscriptSource(tmp_path).management_commentary(COMPANY)
    assert result.available and len(result.evidence) == 1
    item = result.evidence[0]
    assert item.title == "Q3 call: Ann (CEO)" and item.excerpt == "Demand was strong."
    assert item.source_type is SourceType.EARNINGS_TRANSCRIPT


def test_local_transcripts_missing_folder(tmp_path: Path) -> None:
    result = LocalTranscriptSource(tmp_path).management_commentary(COMPANY)
    assert not result.available and "FAKE" in (result.reason or "")


def _sec_release_source(index: dict[str, object] = fakes.FILING_INDEX) -> SecEarningsReleaseSource:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "/submissions/" in url:
            return httpx.Response(200, json=fakes.SUBMISSIONS)
        if url.endswith("/index.json"):
            return httpx.Response(200, json=index)
        if url.endswith("fake-ex99_1.htm"):
            return httpx.Response(200, text=fakes.EX991_HTML)
        return httpx.Response(404)

    http = HttpClient(source="sec", transport=httpx.MockTransport(handler))
    return SecEarningsReleaseSource(SecEdgarClient(http), http)


def test_sec_earnings_release_uses_exhibit_99_1() -> None:
    result = _sec_release_source().management_commentary(COMPANY)
    assert result.available
    item = result.evidence[0]
    assert item.source_type is SourceType.EARNINGS_RELEASE
    assert item.source_url.endswith("/000123456726000004/fake-ex99_1.htm")
    assert item.form_type == "8-K" and "$270 million" in (item.excerpt or "")


def test_sec_earnings_release_without_exhibit_is_unavailable() -> None:
    index = {"directory": {"item": [{"name": "fake-8k.htm"}]}}
    result = _sec_release_source(index).management_commentary(COMPANY)
    assert not result.available and "99.1" in (result.reason or "")


class _Fixed:
    def __init__(self, result: CommentaryResult) -> None:
        self.result = result

    def management_commentary(self, company: Company) -> CommentaryResult:
        return self.result


def test_chain_returns_first_available_or_combined_reason() -> None:
    no_a = _Fixed(CommentaryResult(available=False, reason="a missing"))
    no_b = _Fixed(CommentaryResult(available=False, reason="b missing"))
    yes = _Fixed(CommentaryResult(available=True, evidence=[]))
    assert ChainedCommentarySource([no_a, yes]).management_commentary(COMPANY).available
    combined = ChainedCommentarySource([no_a, no_b]).management_commentary(COMPANY)
    assert not combined.available and combined.reason == "a missing; b missing"

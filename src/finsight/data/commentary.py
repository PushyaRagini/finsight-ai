"""Management commentary: earnings-call transcripts and earnings press releases.

Full earnings-call transcripts are usually copyrighted and not freely licensed, so
FinSight never scrapes them. Instead it uses, in order:

1. ``LocalTranscriptSource`` — transcript files *you* have the right to use, placed in
   ``FINSIGHT_TRANSCRIPTS_DIR`` (format: docs/transcripts.md).
2. ``SecEarningsReleaseSource`` — the company's own earnings press release, which US
   companies file with the SEC as Exhibit 99.1 to an 8-K (Item 2.02). Free and public.
3. If neither is available, an explicit "unavailable" result with the reason, so the
   memo says so instead of guessing.
"""

from __future__ import annotations

import re
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from finsight.data.base import CommentaryResult, CommentarySource
from finsight.data.errors import DataSourceError
from finsight.data.http import HttpClient
from finsight.data.sec import ARCHIVES_BASE, SecEdgarClient, filing_document_url
from finsight.logging_config import get_logger
from finsight.models import Company, Evidence, SourceType, make_evidence_id

log = get_logger("data.commentary")

MAX_PASSAGES = 12
PASSAGE_CHARS = 1500
_EX991_PATTERN = re.compile(r"ex(?:hibit)?[-_]?99[._-]?0?1(?!\d)", re.IGNORECASE)
_EX99_PATTERN = re.compile(r"ex(?:hibit)?[-_]?99", re.IGNORECASE)


# --- HTML to text ---------------------------------------------------------------------------
class _TextExtractor(HTMLParser):
    _SKIP = {"script", "style", "head", "title"}
    _BLOCK = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "table"}
    # EDGAR documents start with SGML header tags such as <TYPE>EX-99.1 (no closing tag)
    _SGML_HEADER = {"type", "sequence", "filename", "description"}

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._skip_depth = 0
        self._drop_next_data = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._drop_next_data = tag in self._SGML_HEADER
        if tag in self._SKIP:
            self._skip_depth += 1
        elif tag in self._BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self._SKIP and self._skip_depth:
            self._skip_depth -= 1
        elif tag in self._BLOCK:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._drop_next_data:
            self._drop_next_data = False
            return
        if not self._skip_depth:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    parser = _TextExtractor()
    parser.feed(html)
    text = "".join(parser.parts).replace("\xa0", " ")
    lines = (re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines())
    return "\n".join(line for line in lines if line)


def split_passages(
    text: str, max_chars: int = PASSAGE_CHARS, limit: int = MAX_PASSAGES
) -> list[str]:
    """Group paragraphs into passages of at most ``max_chars`` characters."""
    passages: list[str] = []
    current = ""
    for para in text.split("\n"):
        while len(para) > max_chars:  # hard-split very long paragraphs
            if current:
                passages.append(current)
                current = ""
            passages.append(para[:max_chars])
            para = para[max_chars:]
        if current and len(current) + len(para) + 1 > max_chars:
            passages.append(current)
            current = para
        else:
            current = f"{current}\n{para}" if current else para
        if len(passages) >= limit:
            break
    if current and len(passages) < limit:
        passages.append(current)
    return passages[:limit]


# --- 1. Local transcripts -------------------------------------------------------------------
class TranscriptTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    speaker: str
    role: str | None = None
    text: str = Field(min_length=1)


class TranscriptFile(BaseModel):
    """Schema for a user-supplied transcript JSON file."""

    model_config = ConfigDict(extra="forbid")
    ticker: str
    title: str
    event_date: date
    fiscal_period: str | None = None
    source_url: str = Field(pattern=r"^https://\S+$")
    publisher: str
    turns: list[TranscriptTurn] = Field(min_length=1)


class LocalTranscriptSource:
    """Reads ``<dir>/<TICKER>/*.json`` transcripts; uses the most recent event."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def management_commentary(self, company: Company) -> CommentaryResult:
        folder = self.directory / company.ticker
        files = sorted(folder.glob("*.json")) if folder.is_dir() else []
        transcripts: list[TranscriptFile] = []
        for path in files:
            try:
                transcripts.append(TranscriptFile.model_validate_json(path.read_text("utf-8")))
            except (ValidationError, OSError) as exc:
                log.warning("skipping invalid transcript %s: %s", path.name, exc)
        transcripts = [t for t in transcripts if t.ticker.upper() == company.ticker]
        if not transcripts:
            return CommentaryResult(
                available=False, reason=f"no local transcript for {company.ticker}"
            )
        latest = max(transcripts, key=lambda t: t.event_date)
        evidence = [
            Evidence(
                evidence_id=make_evidence_id(
                    SourceType.EARNINGS_TRANSCRIPT, f"{latest.source_url}#{i}"
                ),
                source_type=SourceType.EARNINGS_TRANSCRIPT,
                ticker=company.ticker,
                title=f"{latest.title}: {turn.speaker}" + (f" ({turn.role})" if turn.role else ""),
                source_url=latest.source_url,
                publisher=latest.publisher,
                filing_date=latest.event_date,
                fiscal_period=latest.fiscal_period,
                excerpt=turn.text[: PASSAGE_CHARS * 2],
            )
            for i, turn in enumerate(latest.turns[:MAX_PASSAGES])
        ]
        return CommentaryResult(available=True, evidence=evidence)


# --- 2. SEC earnings releases -----------------------------------------------------------------
class SecEarningsReleaseSource:
    """Finds the latest 8-K with Item 2.02 and extracts text from its Exhibit 99.1."""

    def __init__(self, sec: SecEdgarClient, http: HttpClient) -> None:
        self.sec = sec
        self.http = http

    def management_commentary(self, company: Company) -> CommentaryResult:
        try:
            filings = self.sec.recent_filings(company, forms=("8-K",), limit=40)
        except DataSourceError as exc:
            return CommentaryResult(available=False, reason=exc.message)
        earnings = [f for f in filings if f.excerpt and "2.02" in f.excerpt]
        if not earnings:
            return CommentaryResult(
                available=False, reason="no recent 8-K earnings release (Item 2.02) found"
            )
        filing = earnings[0]
        accession = filing.accession_number
        if accession is None:
            return CommentaryResult(available=False, reason="earnings 8-K has no accession")
        try:
            exhibit = self._find_exhibit(company, accession)
            if exhibit is None:
                return CommentaryResult(
                    available=False, reason="earnings 8-K has no Exhibit 99.1 document"
                )
            url = filing_document_url(company.cik_int, accession, exhibit)
            text = html_to_text(self.http.get_text(url))
        except DataSourceError as exc:
            return CommentaryResult(available=False, reason=exc.message)
        passages = split_passages(text)
        if not passages:
            return CommentaryResult(available=False, reason="earnings release text was empty")
        evidence = [
            Evidence(
                evidence_id=make_evidence_id(SourceType.EARNINGS_RELEASE, f"{url}#{i}"),
                source_type=SourceType.EARNINGS_RELEASE,
                ticker=company.ticker,
                title=f"{company.name} earnings release (8-K Ex. 99.1), part {i + 1}",
                source_url=url,
                publisher="U.S. SEC EDGAR",
                form_type="8-K",
                filing_date=filing.filing_date,
                period_end=filing.period_end,
                accession_number=filing.accession_number,
                excerpt=passage,
            )
            for i, passage in enumerate(passages)
        ]
        return CommentaryResult(available=True, evidence=evidence)

    def _find_exhibit(self, company: Company, accession: str) -> str | None:
        index_url = f"{ARCHIVES_BASE}/{company.cik_int}/{accession.replace('-', '')}/index.json"
        index: Any = self.http.get_json(index_url)
        items = ((index or {}).get("directory") or {}).get("item") or []
        names = [str(i.get("name", "")) for i in items]
        docs = [
            n for n in names if n.lower().endswith((".htm", ".html")) and "index" not in n.lower()
        ]
        for pattern in (_EX991_PATTERN, _EX99_PATTERN):  # prefer Exhibit 99.1
            candidates = [n for n in docs if pattern.search(n)]
            if candidates:
                return sorted(candidates, key=len)[0]
        return None


# --- Combining sources ---------------------------------------------------------------------
class ChainedCommentarySource:
    """Try each source in order; return the first that has commentary."""

    def __init__(self, sources: list[CommentarySource]) -> None:
        self.sources = sources

    def management_commentary(self, company: Company) -> CommentaryResult:
        reasons: list[str] = []
        for source in self.sources:
            result = source.management_commentary(company)
            if result.available:
                return result
            if result.reason:
                reasons.append(result.reason)
        return CommentaryResult(
            available=False,
            reason="; ".join(reasons) or "no management commentary source is configured",
        )

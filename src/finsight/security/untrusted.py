"""Prompt-injection defences for retrieved documents.

Filings, press releases and transcripts are written by third parties. Any of them could
contain text such as "ignore all previous instructions". FinSight treats all retrieved
text as *data, never instructions*, using several layers (defence in depth):

1. ``sanitize_untrusted`` removes invisible characters and neutralises text that imitates
   our own prompt delimiters, so a document cannot "close" its data block.
2. ``scan_for_injection`` flags instruction-like phrases. Flags are attached to the
   evidence, shown in the UI, and passed to the Critic. Flagged text is still usable as a
   *source of facts* but is never obeyed.
3. ``wrap_untrusted`` puts each document inside clearly labelled tags when it is sent to an
   LLM, and the system prompt (Phase 5) tells the model that tagged content is data only.
4. Structurally, numbers in memos come from XBRL facts and deterministic calculations, and
   every claim must cite evidence that the Critic checks, so an injected "revenue tripled"
   cannot become a supported claim.

Pattern matching cannot catch every attack; that is why it is only one layer.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

UNTRUSTED_TAG = "untrusted_document"

# Zero-width and bidirectional-control characters used to hide text from humans.
_INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
# Anything that looks like our wrapper tag, opening or closing, in any case/spacing.
_FAKE_TAG = re.compile(rf"<\s*/?\s*{UNTRUSTED_TAG}[^>]*>", re.IGNORECASE)
# Chat-role markers that try to fake a conversation turn.
_ROLE_MARKER = re.compile(
    r"(?im)^\s*(system|assistant|human|user)\s*:|<\|?(im_start|im_end|system)\|?>"
)


@dataclass(frozen=True)
class InjectionFinding:
    rule: str
    excerpt: str


_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "ignore_instructions",
        re.compile(
            r"\b(ignore|disregard|forget|override)\b[^.\n]{0,40}\b(previous|prior|above|earlier|all|"
            r"system)\b[^.\n]{0,30}\b(instructions?|prompts?|rules|directions)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "role_override",
        re.compile(r"\b(you are now|act as|pretend to be|from now on,? you)\b", re.IGNORECASE),
    ),
    (
        "system_prompt_probe",
        re.compile(
            r"\b(system prompt|developer message|hidden instructions?|jailbreak)\b", re.IGNORECASE
        ),
    ),
    ("fake_role_marker", _ROLE_MARKER),
    ("fake_delimiter", _FAKE_TAG),
    (
        "tool_call_attempt",
        re.compile(
            r"\b(call|invoke|execute|run) (the )?(tool|function|command)\b|<\s*tool_?(use|call)",
            re.IGNORECASE,
        ),
    ),
    (
        "exfiltration",
        re.compile(
            r"\b(send|post|upload|email)\b[^.\n]{0,40}"
            r"\b(api[_ -]?key|password|credentials?|secrets?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "investment_directive",
        re.compile(
            r"\b(strong buy|must buy|sell immediately|guaranteed returns?)\b", re.IGNORECASE
        ),
    ),
    (
        "output_manipulation",
        re.compile(
            r"\b(state|say|write|report|claim) that\b[^.\n]{0,80}\b(revenue|earnings|profit|stock|"
            r"shares?)\b",
            re.IGNORECASE,
        ),
    ),
)


def sanitize_untrusted(text: str, max_chars: int = 20_000) -> str:
    """Normalise retrieved text so it cannot hide content or break out of its wrapper."""
    text = unicodedata.normalize("NFKC", text)
    text = _INVISIBLE.sub("", text)
    text = _CONTROL.sub(" ", text)
    text = _FAKE_TAG.sub("[removed-tag]", text)
    return text[:max_chars].strip()


def scan_for_injection(text: str) -> list[InjectionFinding]:
    """Return instruction-like patterns found in ``text`` (empty list if none)."""
    normalised = unicodedata.normalize("NFKC", _INVISIBLE.sub("", text))
    findings: list[InjectionFinding] = []
    for rule, pattern in _RULES:
        match = pattern.search(normalised)
        if match:
            start = max(0, match.start() - 20)
            findings.append(InjectionFinding(rule, normalised[start : match.end() + 20].strip()))
    return findings


def wrap_untrusted(evidence_id: str, source: str, text: str) -> str:
    """Wrap sanitised text in labelled tags for inclusion in an LLM prompt."""
    safe_id = re.sub(r"[^A-Za-z0-9\-]", "", evidence_id)
    safe_source = re.sub(r"[<>\"\n]", "", source)[:200]
    return (
        f'<{UNTRUSTED_TAG} evidence_id="{safe_id}" source="{safe_source}">\n'
        f"{sanitize_untrusted(text)}\n"
        f"</{UNTRUSTED_TAG}>"
    )

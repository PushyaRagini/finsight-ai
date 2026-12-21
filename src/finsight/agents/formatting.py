"""Number formatting for memos, and number extraction for the Critic.

The writer is given pre-formatted values (``display_value``) and told to copy them exactly.
The Critic then extracts every percentage, dollar amount and multiple from a claim and checks
that each one matches a value in the claim's cited metrics, facts or source text.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_SCALE = {"": 1.0, "K": 1e3, "M": 1e6, "B": 1e9, "T": 1e12}
_SCALE_WORDS = {"thousand": "K", "million": "M", "billion": "B", "trillion": "T"}

_NUMBER_RE = re.compile(
    r"(?P<neg>[-−])?(?P<dollar>\$)?(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"\s?(?P<suffix>%|x\b|[KMBT]\b|thousand\b|million\b|billion\b|trillion\b)?",
)


def display_value(value: float | None, unit: str) -> str:
    if value is None:
        return "n/a"
    if unit == "ratio":
        pct = value * 100
        return f"{0.0 if round(pct, 1) == 0 else pct:.1f}%"  # avoid "-0.0%"
    if unit == "x":
        return f"{value:.1f}x"
    if unit == "shares":
        return f"{value / 1e6:,.1f}M shares"
    if unit in ("USD", "USD/shares"):
        sign = "-" if value < 0 else ""
        v = abs(value)
        if v >= 1e9:
            return f"{sign}${v / 1e9:,.2f}B"
        if v >= 1e6:
            return f"{sign}${v / 1e6:,.1f}M"
        return f"{sign}${v:,.2f}"
    return f"{value:,.2f}"


@dataclass(frozen=True)
class NumberToken:
    raw: str
    value: float
    kind: str  # percent | usd | multiple


def extract_numbers(text: str) -> list[NumberToken]:
    """Percentages, dollar amounts and multiples in ``text`` (plain numbers are ignored)."""
    tokens: list[NumberToken] = []
    for m in _NUMBER_RE.finditer(text):
        suffix = m.group("suffix") or ""
        dollar = bool(m.group("dollar"))
        value = float(m.group("num").replace(",", ""))
        if m.group("neg"):
            value = -value
        if suffix == "%":
            tokens.append(NumberToken(m.group(0).strip(), value, "percent"))
        elif suffix == "x":
            tokens.append(NumberToken(m.group(0).strip(), value, "multiple"))
        elif dollar:
            scale = _SCALE_WORDS.get(suffix, suffix)
            tokens.append(NumberToken(m.group(0).strip(), value * _SCALE.get(scale, 1.0), "usd"))
    return tokens


def _decimals(raw: str) -> int:
    m = re.search(r"\.(\d+)", raw)
    return len(m.group(1)) if m else 0


def token_matches(
    token: NumberToken, values: list[tuple[float, str]], source_tokens: list[NumberToken]
) -> bool:
    """Does ``token`` equal (to its displayed precision) one of the allowed values?"""
    for other in source_tokens:  # numbers quoted from the source text itself
        if (
            other.kind == token.kind
            and abs(abs(other.value) - abs(token.value)) <= 1e-9 + abs(other.value) * 0.005
        ):
            return True
    for value, unit in values:
        if token.kind == "percent" and unit == "ratio":
            tolerance = 0.5 * 10 ** -_decimals(token.raw) + 1e-9
            if abs(abs(token.value) - abs(value * 100)) <= tolerance:
                return True
        elif token.kind == "multiple" and unit == "x":
            tolerance = 0.5 * 10 ** -_decimals(token.raw) + 1e-9
            if abs(token.value - value) <= tolerance:
                return True
        elif token.kind == "usd" and unit in ("USD", "USD/shares"):
            if value == 0:
                continue
            # allow rounding at the displayed precision (e.g. $1.55B for 1,545.6M)
            if abs(abs(token.value) - abs(value)) <= max(abs(value) * 0.006, 0.005):
                return True
    return False

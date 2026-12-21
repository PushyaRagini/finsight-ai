"""Logging setup with secret redaction.

Every log line passes through ``RedactingFilter``, which masks anything that looks
like an API key, so a careless ``logger.info(headers)`` cannot leak credentials.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import UTC, datetime

# Patterns for common secret formats. Order matters: specific before generic.
_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"sk-ant-[A-Za-z0-9_\-]{8,}"),  # Anthropic keys
    re.compile(r"sk-[A-Za-z0-9_\-]{16,}"),  # OpenAI-style keys
    # key = value / "key": "value" / 'key': 'value' / Authorization: Bearer value
    re.compile(
        r"(?i)(api[_-]?key|authorization|password|secret|token)"
        r"([\"']?\s*[=:]\s*[\"']?(?:bearer\s+)?)([^\s\"',}]+)"
    ),
)
REDACTED = "[REDACTED]"


def redact(text: str) -> str:
    """Mask secret-looking substrings in ``text``."""
    text = _SECRET_PATTERNS[0].sub(REDACTED, text)
    text = _SECRET_PATTERNS[1].sub(REDACTED, text)
    return _SECRET_PATTERNS[2].sub(lambda m: f"{m.group(1)}{m.group(2)}{REDACTED}", text)


class RedactingFilter(logging.Filter):
    """Rewrites each record's final message with secrets masked."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact(record.getMessage())
        record.args = None
        return True


class JsonFormatter(logging.Formatter):
    """One JSON object per line: easy to search in log tools."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for key in ("agent", "ticker", "run_id", "tool"):
            if hasattr(record, key):
                payload[key] = getattr(record, key)
        if record.exc_info:
            payload["exc"] = redact(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO", json_output: bool = False) -> None:
    """Configure the ``finsight`` logger tree. Safe to call more than once."""
    root = logging.getLogger("finsight")
    root.setLevel(level)
    root.handlers.clear()
    handler = logging.StreamHandler()
    handler.addFilter(RedactingFilter())
    handler.setFormatter(
        JsonFormatter()
        if json_output
        else logging.Formatter("%(asctime)s %(levelname)-8s %(name)s: %(message)s")
    )
    root.addHandler(handler)
    root.propagate = False


def get_logger(name: str) -> logging.Logger:
    """Return a logger under the ``finsight`` namespace."""
    return logging.getLogger(name if name.startswith("finsight") else f"finsight.{name}")

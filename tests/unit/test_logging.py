import json
import logging

import pytest

from finsight.logging_config import (
    REDACTED,
    JsonFormatter,
    RedactingFilter,
    configure_logging,
    get_logger,
    redact,
)


@pytest.mark.parametrize(
    "text",
    [
        "key=sk-ant-api03-abcdefghijklmnop",
        "using sk-abcdefghijklmnopqrstuvwx",
        "headers: {'x-api-key': 'abc123secret'}",
        "Authorization: Bearer xyz-token-value",
        'payload {"api_key": "hunter2"}',
    ],
)
def test_redact_masks_secrets(text: str) -> None:
    out = redact(text)
    assert REDACTED in out
    for leaked in ("abcdefghijklmnop", "abc123secret", "xyz-token-value", "hunter2"):
        assert leaked not in out


def test_redact_leaves_normal_text() -> None:
    assert redact("Revenue grew 12% in FY2025") == "Revenue grew 12% in FY2025"


def test_filter_redacts_formatted_args() -> None:
    record = logging.LogRecord(
        "finsight.x",
        logging.INFO,
        __file__,
        1,
        "calling with %s",
        ("sk-ant-api03-zzzzzzzzzzzz",),
        None,
    )
    RedactingFilter().filter(record)
    assert "zzzzzzzz" not in record.getMessage()


def test_json_formatter_outputs_json() -> None:
    record = logging.LogRecord("finsight.x", logging.WARNING, __file__, 1, "hello", None, None)
    record.ticker = "DEMO"
    data = json.loads(JsonFormatter().format(record))
    assert data["msg"] == "hello" and data["level"] == "WARNING" and data["ticker"] == "DEMO"


def test_configure_logging_is_idempotent() -> None:
    configure_logging("DEBUG")
    configure_logging("INFO", json_output=True)
    root = logging.getLogger("finsight")
    assert len(root.handlers) == 1
    assert get_logger("agents").name == "finsight.agents"

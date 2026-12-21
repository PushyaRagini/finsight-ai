"""Shared pieces for FinSight's MCP servers: the response envelope and input checks.

Every tool returns a ``ToolResponse``-style object instead of raising, so that a client
(or an LLM) can always tell apart:

* ``ok=True``                       data is present,
* ``error_code="unavailable"``      the source has nothing (e.g. no transcript),
* ``error_code="upstream"``         the source failed after retries,
* ``error_code="invalid_input"``    the arguments were rejected.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from enum import StrEnum

from pydantic import BaseModel

from finsight.data.errors import DataUnavailableError, UpstreamError
from finsight.logging_config import get_logger
from finsight.models.evidence import TICKER_PATTERN

log = get_logger("mcp.server")


class ErrorCode(StrEnum):
    UNAVAILABLE = "unavailable"
    UPSTREAM = "upstream"
    INVALID_INPUT = "invalid_input"


class ToolError(BaseModel):
    code: ErrorCode
    message: str


class InvalidInputError(ValueError):
    pass


def normalise_ticker(ticker: str) -> str:
    value = ticker.strip().upper()
    if not re.match(TICKER_PATTERN, value):
        raise InvalidInputError(f"invalid ticker {ticker!r}")
    return value


def run_tool[R: BaseModel](tool: str, build: Callable[[], R], fail: Callable[[ToolError], R]) -> R:
    """Run ``build`` and convert expected failures into an error envelope."""
    try:
        return build()
    except InvalidInputError as exc:
        error = ToolError(code=ErrorCode.INVALID_INPUT, message=str(exc))
    except DataUnavailableError as exc:
        error = ToolError(code=ErrorCode.UNAVAILABLE, message=exc.message)
    except UpstreamError as exc:
        error = ToolError(code=ErrorCode.UPSTREAM, message=exc.message)
    log.warning("tool %s failed: %s", tool, error.message, extra={"tool": tool})
    return fail(error)

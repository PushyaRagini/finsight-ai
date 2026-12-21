"""Errors raised by data sources. Agents catch these and degrade gracefully."""

from __future__ import annotations


class DataSourceError(Exception):
    """Base class for every data-layer failure."""

    def __init__(self, source: str, message: str) -> None:
        super().__init__(f"[{source}] {message}")
        self.source = source
        self.message = message


class DataUnavailableError(DataSourceError):
    """The source works but has nothing for this request (e.g. no transcript, unknown ticker)."""


class UpstreamError(DataSourceError):
    """The source failed (network error, 5xx, rate limited, bad payload) after retries."""

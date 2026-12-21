"""Shared HTTP layer: rate limiting, caching, retries with backoff, and logging.

Every external call in FinSight goes through ``HttpClient.get_bytes``. That gives one place
to enforce politeness (rate limits, User-Agent), resilience (retries on network errors,
429 and 5xx, honouring ``Retry-After``) and observability (one log line per request).
"""

from __future__ import annotations

import json
from typing import Any

import httpx
from tenacity import (
    RetryCallState,
    Retrying,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential_jitter,
)

from finsight.data.cache import ResponseCache
from finsight.data.errors import DataUnavailableError, UpstreamError
from finsight.data.rate_limiter import RateLimiter
from finsight.logging_config import get_logger

log = get_logger("data.http")

RETRYABLE_STATUS = {429, 500, 502, 503, 504}
MAX_RETRY_AFTER_SECONDS = 30.0


class _RetryableHTTPError(Exception):
    def __init__(self, status: int, retry_after: float | None) -> None:
        super().__init__(f"HTTP {status}")
        self.status = status
        self.retry_after = retry_after


def _is_retryable(exc: BaseException) -> bool:
    return isinstance(exc, _RetryableHTTPError | httpx.TransportError)


def _parse_retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return min(float(value), MAX_RETRY_AFTER_SECONDS)
    except ValueError:
        return None  # HTTP-date form: fall back to exponential backoff


class HttpClient:
    def __init__(
        self,
        *,
        source: str,
        headers: dict[str, str] | None = None,
        rate_limiter: RateLimiter | None = None,
        cache: ResponseCache | None = None,
        timeout: float = 20.0,
        max_retries: int = 3,
        transport: httpx.BaseTransport | None = None,
        backoff_initial: float = 0.5,
        backoff_max: float = 8.0,
    ) -> None:
        self.source = source
        self._limiter = rate_limiter
        self._cache = cache
        self._max_retries = max_retries
        self._backoff_initial = backoff_initial
        self._backoff_max = backoff_max
        self._client = httpx.Client(
            headers=headers or {},
            timeout=timeout,
            transport=transport,
            follow_redirects=True,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> HttpClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _wait(self, state: RetryCallState) -> float:
        exc = state.outcome.exception() if state.outcome else None
        if isinstance(exc, _RetryableHTTPError) and exc.retry_after is not None:
            return exc.retry_after
        backoff = wait_exponential_jitter(multiplier=self._backoff_initial, max=self._backoff_max)
        return float(backoff(state))

    def _fetch_once(self, url: str, params: dict[str, str] | None) -> bytes:
        if self._limiter:
            self._limiter.acquire()
        response = self._client.get(url, params=params)
        log.info(
            "GET %s -> %s", response.request.url, response.status_code, extra={"tool": self.source}
        )
        if response.status_code in RETRYABLE_STATUS:
            raise _RetryableHTTPError(
                response.status_code, _parse_retry_after(response.headers.get("Retry-After"))
            )
        if response.status_code == 404:
            raise DataUnavailableError(self.source, f"not found: {url}")
        if response.status_code >= 400:
            raise UpstreamError(self.source, f"HTTP {response.status_code} for {url}")
        return response.content

    def get_bytes(
        self, url: str, params: dict[str, str] | None = None, *, cache_key: str | None = None
    ) -> bytes:
        """GET ``url`` with caching and retries.

        ``cache_key`` lets callers cache under a URL that excludes secrets (e.g. API keys).
        """
        key = cache_key or str(httpx.URL(url, params=params))
        if self._cache and (cached := self._cache.get(key)) is not None:
            log.debug("cache hit %s", key, extra={"tool": self.source})
            return cached
        retrying = Retrying(
            retry=retry_if_exception(_is_retryable),
            stop=stop_after_attempt(self._max_retries + 1),
            wait=self._wait,
            reraise=True,
        )
        try:
            body = retrying(self._fetch_once, url, params)
        except _RetryableHTTPError as exc:
            raise UpstreamError(self.source, f"gave up after retries: HTTP {exc.status}") from exc
        except httpx.TransportError as exc:
            raise UpstreamError(self.source, f"network error: {type(exc).__name__}") from exc
        if self._cache:
            self._cache.set(key, body)
        return body

    def get_json(self, url: str, params: dict[str, str] | None = None) -> Any:
        body = self.get_bytes(url, params)
        try:
            return json.loads(body)
        except json.JSONDecodeError as exc:
            raise UpstreamError(self.source, f"invalid JSON from {url}") from exc

    def get_text(
        self, url: str, params: dict[str, str] | None = None, *, cache_key: str | None = None
    ) -> str:
        return self.get_bytes(url, params, cache_key=cache_key).decode("utf-8", errors="replace")

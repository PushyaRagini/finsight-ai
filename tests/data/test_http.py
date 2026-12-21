import logging
from pathlib import Path

import httpx
import pytest

from finsight.data.cache import ResponseCache
from finsight.data.errors import DataUnavailableError, UpstreamError
from finsight.data.http import HttpClient, _parse_retry_after
from finsight.data.rate_limiter import RateLimiter
from finsight.logging_config import configure_logging


def make_client(handler, **kwargs) -> HttpClient:  # type: ignore[no-untyped-def]
    return HttpClient(
        source="test",
        transport=httpx.MockTransport(handler),
        backoff_initial=0,
        backoff_max=0,
        **kwargs,
    )


def test_retries_on_503_then_succeeds() -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(503) if len(calls) < 3 else httpx.Response(200, json={"ok": True})

    assert make_client(handler, max_retries=3).get_json("https://x.test/a") == {"ok": True}
    assert len(calls) == 3


def test_gives_up_after_max_retries() -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(500)

    with pytest.raises(UpstreamError, match="gave up"):
        make_client(handler, max_retries=2).get_bytes("https://x.test/a")
    assert len(calls) == 3  # first try + 2 retries


def test_network_errors_are_retried_and_wrapped() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom", request=request)

    with pytest.raises(UpstreamError, match="network error"):
        make_client(handler, max_retries=1).get_bytes("https://x.test/a")


def test_honours_retry_after_header() -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(200, text="fine")

    assert make_client(handler).get_text("https://x.test/a") == "fine"
    assert _parse_retry_after("5") == 5.0
    assert _parse_retry_after("9999") == 30.0  # capped
    assert _parse_retry_after("Wed, 21 Oct 2026 07:28:00 GMT") is None


def test_404_is_unavailable_and_403_is_upstream_without_retry() -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(404 if request.url.path == "/missing" else 403)

    client = make_client(handler)
    with pytest.raises(DataUnavailableError):
        client.get_bytes("https://x.test/missing")
    with pytest.raises(UpstreamError, match="403"):
        client.get_bytes("https://x.test/forbidden")
    assert len(calls) == 2


def test_invalid_json_raises_upstream_error() -> None:
    client = make_client(lambda r: httpx.Response(200, text="<html>"))
    with pytest.raises(UpstreamError, match="invalid JSON"):
        client.get_json("https://x.test/a")


def test_cache_prevents_second_request_and_custom_key_hides_secrets(tmp_path: Path) -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(200, text="data")

    cache = ResponseCache(tmp_path / "c.sqlite3", ttl_seconds=60)
    client = make_client(handler, cache=cache)
    for _ in range(2):
        client.get_text("https://x.test/p", {"apikey": "SECRET123"}, cache_key="https://x.test/p")
    assert len(calls) == 1 and "SECRET123" in calls[0]  # the key is sent...
    assert cache.get("https://x.test/p") == b"data"  # ...but stored under a key-free URL
    assert "SECRET123" not in (tmp_path / "c.sqlite3").read_bytes().decode("latin-1")


def test_sends_configured_headers() -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["ua"] = request.headers.get("User-Agent")
        return httpx.Response(200, text="ok")

    make_client(handler, headers={"User-Agent": "FinSightTest test@example.com"}).get_text(
        "https://x.test/a"
    )
    assert seen["ua"] == "FinSightTest test@example.com"


def test_request_log_redacts_api_key(caplog: pytest.LogCaptureFixture) -> None:
    configure_logging("INFO")
    logger = logging.getLogger("finsight")
    logger.propagate = True  # let caplog see the records
    try:
        with caplog.at_level(logging.INFO, logger="finsight"):
            make_client(lambda r: httpx.Response(200, text="ok")).get_text(
                "https://x.test/q", {"s": "aapl.us", "apikey": "TOPSECRET99"}
            )
        handler = logger.handlers[0]
        rendered = [handler.format(r) for r in caplog.records if handler.filter(r)]
    finally:
        logger.propagate = False
    assert rendered and all("TOPSECRET99" not in line for line in rendered)


def test_rate_limiter_spaces_calls() -> None:
    now = [0.0]
    slept: list[float] = []

    def sleep(seconds: float) -> None:
        slept.append(seconds)
        now[0] += seconds

    limiter = RateLimiter(4, clock=lambda: now[0], sleep=sleep)
    for _ in range(3):
        limiter.acquire()
    assert slept == [0.25, 0.25]
    with pytest.raises(ValueError):
        RateLimiter(0)


def test_cache_expires_after_ttl(tmp_path: Path) -> None:
    now = [1000.0]
    cache = ResponseCache(tmp_path / "c.sqlite3", ttl_seconds=10, clock=lambda: now[0])
    cache.set("u", b"v")
    assert cache.get("u") == b"v"
    now[0] += 11
    assert cache.get("u") is None
    assert ResponseCache(tmp_path / "d.sqlite3", ttl_seconds=0).get("u") is None
    cache.clear()

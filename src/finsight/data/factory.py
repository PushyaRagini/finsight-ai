"""Builds the right data sources for the current settings (demo or live)."""

from __future__ import annotations

from dataclasses import dataclass

from finsight.config import Settings
from finsight.data.base import CommentarySource, MarketDataSource, SecDataSource
from finsight.data.cache import ResponseCache
from finsight.data.commentary import (
    ChainedCommentarySource,
    LocalTranscriptSource,
    SecEarningsReleaseSource,
)
from finsight.data.demo_sources import DemoCommentarySource, DemoMarketSource, DemoSecSource
from finsight.data.http import HttpClient
from finsight.data.market import StooqClient
from finsight.data.rate_limiter import RateLimiter
from finsight.data.sec import SecEdgarClient


@dataclass
class DataSources:
    sec: SecDataSource
    market: MarketDataSource
    commentary: CommentarySource
    is_demo: bool


def build_data_sources(settings: Settings) -> DataSources:
    if settings.demo_mode:
        return DataSources(
            sec=DemoSecSource(),
            market=DemoMarketSource(),
            commentary=DemoCommentarySource(),
            is_demo=True,
        )

    cache = ResponseCache(settings.cache_dir / "http_cache.sqlite3", settings.cache_ttl_seconds)
    sec_http = HttpClient(
        source="sec",
        headers={"User-Agent": settings.sec_user_agent or "", "Accept-Encoding": "gzip, deflate"},
        rate_limiter=RateLimiter(settings.sec_max_requests_per_second),
        cache=cache,
        timeout=settings.http_timeout_seconds,
        max_retries=settings.http_max_retries,
    )
    market_http = HttpClient(
        source="stooq",
        rate_limiter=RateLimiter(1.0),
        cache=cache,
        timeout=settings.http_timeout_seconds,
        max_retries=settings.http_max_retries,
    )
    sec = SecEdgarClient(sec_http)
    commentary_sources: list[CommentarySource] = []
    if settings.transcripts_dir:
        commentary_sources.append(LocalTranscriptSource(settings.transcripts_dir))
    commentary_sources.append(SecEarningsReleaseSource(sec, sec_http))
    stooq_key = settings.stooq_api_key.get_secret_value() if settings.stooq_api_key else None
    return DataSources(
        sec=sec,
        market=StooqClient(market_http, stooq_key),
        commentary=ChainedCommentarySource(commentary_sources),
        is_demo=False,
    )

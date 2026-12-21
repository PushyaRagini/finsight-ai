"""Data layer: live clients (SEC EDGAR, Stooq, earnings commentary) and demo sources."""

from finsight.data.base import (
    CommentaryResult,
    CommentarySource,
    FactsBundle,
    MarketDataSource,
    PriceBundle,
    SecDataSource,
)
from finsight.data.errors import DataSourceError, DataUnavailableError, UpstreamError
from finsight.data.factory import DataSources, build_data_sources

__all__ = [
    "CommentaryResult",
    "CommentarySource",
    "DataSourceError",
    "DataSources",
    "DataUnavailableError",
    "FactsBundle",
    "MarketDataSource",
    "PriceBundle",
    "SecDataSource",
    "UpstreamError",
    "build_data_sources",
]

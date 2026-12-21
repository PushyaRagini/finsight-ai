"""Command-line entry point.

* ``finsight info``          show configuration (no secret values)
* ``finsight demo-check``    validate the synthetic demo fixture
* ``finsight fetch TICKER``  run every data source for a ticker and summarise the result

Later phases add ``finsight research TICKER``.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, timedelta

from finsight import __version__
from finsight.config import get_settings
from finsight.data import DataSourceError, build_data_sources
from finsight.demo import load_demo_dataset
from finsight.logging_config import configure_logging, get_logger


def _cmd_info() -> int:
    settings = get_settings()
    print(json.dumps({"version": __version__, **settings.public_summary()}, indent=2))
    return 0


def _cmd_demo_check() -> int:
    ds = load_demo_dataset()
    print(ds.notice)
    print(f"Company:  {ds.company.name} ({ds.company.ticker})  [fictional]")
    print(f"Evidence: {len(ds.evidence)} items")
    print(f"Facts:    {len(ds.facts)} reported values")
    print(
        f"Prices:   {len(ds.prices.points)} bars "
        f"({ds.prices.points[0].day} to {ds.prices.points[-1].day})"
    )
    return 0


def _cmd_fetch(ticker: str) -> int:
    """Exercise each data source and report what came back (or why it didn't)."""
    sources = build_data_sources(get_settings())
    label = "DEMO (synthetic data)" if sources.is_demo else "LIVE"
    print(f"Mode: {label}")
    try:
        company = sources.sec.lookup_company(ticker)
    except DataSourceError as exc:
        print(f"Company lookup failed: {exc.message}")
        return 1
    print(f"Company: {company.name} ({company.ticker}), CIK {company.cik}")

    try:
        filings = sources.sec.recent_filings(company, limit=5)
        print(f"Recent filings: {len(filings)}")
        for item in filings:
            print(f"  - {item.form_type} filed {item.filing_date}  <{item.source_url}>")
    except DataSourceError as exc:
        print(f"Filings unavailable: {exc.message}")

    try:
        bundle = sources.sec.financial_facts(company)
        annual = [f for f in bundle.facts if f.fiscal_period == "FY" and f.concept == "Revenues"]
        print(f"XBRL facts: {len(bundle.facts)} values from {len(bundle.evidence)} filings")
        for fact in annual:
            print(f"  - Revenue FY{fact.fiscal_year}: {fact.value:,.0f} {fact.unit}")
    except DataSourceError as exc:
        print(f"Financial facts unavailable: {exc.message}")

    end = date.today()
    try:
        prices = sources.market.daily_prices(company.ticker, end - timedelta(days=365), end)
        pts = prices.series.points
        print(f"Prices: {len(pts)} days, {pts[0].day} to {pts[-1].day}, last close {pts[-1].close}")
    except DataSourceError as exc:
        print(f"Prices unavailable: {exc.message}")

    result = sources.commentary.management_commentary(company)
    if result.available:
        print(
            f"Management commentary: {len(result.evidence)} passages "
            f"from <{result.evidence[0].source_url}>"
        )
    else:
        print(f"Management commentary unavailable: {result.reason}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="finsight", description="FinSight AI research analyst")
    parser.add_argument("--version", action="version", version=f"finsight {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("info", help="show the active configuration (secrets are never printed)")
    sub.add_parser("demo-check", help="load and validate the bundled demo fixture")
    fetch = sub.add_parser("fetch", help="fetch filings, facts, prices and commentary")
    fetch.add_argument("ticker", help="e.g. AAPL (or DEMO in demo mode)")
    args = parser.parse_args(argv)

    try:
        settings = get_settings()
    except ValueError as exc:  # pydantic ValidationError is a ValueError
        print(f"Configuration error:\n{exc}", file=sys.stderr)
        return 2
    configure_logging(settings.log_level, settings.log_json)
    get_logger("cli").debug("running command %s", args.command)

    if args.command == "info":
        return _cmd_info()
    if args.command == "fetch":
        return _cmd_fetch(args.ticker)
    return _cmd_demo_check()


if __name__ == "__main__":
    raise SystemExit(main())

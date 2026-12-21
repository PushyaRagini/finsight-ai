"""Command-line entry point: ``finsight info`` and ``finsight demo-check``.

Later phases add ``finsight research TICKER``.
"""

from __future__ import annotations

import argparse
import json
import sys

from finsight import __version__
from finsight.config import get_settings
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="finsight", description="FinSight AI research analyst")
    parser.add_argument("--version", action="version", version=f"finsight {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("info", help="show the active configuration (secrets are never printed)")
    sub.add_parser("demo-check", help="load and validate the bundled demo fixture")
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
    return _cmd_demo_check()


if __name__ == "__main__":
    raise SystemExit(main())

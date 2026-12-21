"""Command-line entry point.

* ``finsight info``          show configuration (no secret values)
* ``finsight demo-check``    validate the synthetic demo fixture
* ``finsight fetch TICKER``  run every data source for a ticker and summarise the result
* ``finsight mcp-check TICKER``  launch the MCP servers over stdio and call every tool
* ``finsight analyze TICKER``  compute financial metrics and risk flags
* ``finsight research TICKER``  run the full multi-agent workflow and write a memo
* ``finsight history``         list saved runs (``--show RUN_ID`` prints a memo)
* ``finsight eval``            run the evaluation suite
* ``finsight ui``              open the Streamlit dashboard
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import date, timedelta
from typing import Any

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


def _format_value(value: float | None, unit: str) -> str:
    if value is None:
        return "n/a"
    if unit == "ratio":
        return f"{value * 100:.1f}%"
    if unit == "x":
        return f"{value:.2f}x"
    if unit == "USD" and abs(value) >= 1_000_000:
        return f"${value / 1e6:,.1f}M"
    return f"{value:,.2f}"


def _cmd_analyze(ticker: str) -> int:
    from finsight.analysis import analyze

    sources = build_data_sources(get_settings())
    try:
        company = sources.sec.lookup_company(ticker)
        facts = sources.sec.financial_facts(company).facts
    except DataSourceError as exc:
        print(f"Cannot analyse {ticker}: {exc.message}")
        return 1
    end = date.today()
    try:
        prices = sources.market.daily_prices(company.ticker, end - timedelta(days=365), end)
        series = prices.series
    except DataSourceError as exc:
        print(f"(prices unavailable: {exc.message})")
        series = None
    result = analyze(company.ticker, facts, series)
    print(f"{company.name} ({company.ticker})" + ("  [DEMO DATA]" if sources.is_demo else ""))
    for category in ("growth", "profitability", "cash_flow", "leverage", "market", "valuation"):
        rows = [m for m in result.metrics if m.category == category]
        if not rows:
            continue
        print(f"\n{category.replace('_', ' ').title()}")
        for m in rows:
            extra = f"   ({m.note})" if m.value is None else ""
            print(f"  {m.label:<55} {_format_value(m.value, m.unit):>12}{extra}")
    print("\nRisk flags:" if result.risk_flags else "\nRisk flags: none triggered")
    for flag in result.risk_flags:
        print(f"  [{flag.severity.value}] {flag.description}  (rule: {flag.rule})")
    for note in result.notes:
        print(f"Note: {note}")
    return 0


def _save_run(final: dict[str, Any], markdown: str | None) -> None:
    """Record the run in the history database. A storage problem never fails the run."""
    settings = get_settings()
    if not settings.save_runs:
        return
    from finsight.storage import RunStore

    try:
        store = RunStore.from_settings(settings)
        run_id = store.save(final, markdown, settings)
        store.close()
        print(f"Saved to run history as {run_id} (see `finsight history`)")
    except Exception as exc:  # noqa: BLE001
        print(f"Warning: could not save run history: {exc}", file=sys.stderr)


async def _research(ticker: str, out: str | None) -> int:
    from pathlib import Path

    from finsight.agents import stream_research
    from finsight.report import memo_to_markdown

    final: dict[str, Any] = {}
    async for node, update in stream_research(ticker):
        if node == "__final__":
            final = update
            continue
        for run in (update.get("agent_runs") or {}).values():
            print(f"  [{run.agent.value:<18}] {run.status.value:<9} {run.message}")
    memo = final.get("memo")
    status = str(final.get("status", "failed"))
    if memo is None:
        print(f"Research failed: {'; '.join(final.get('errors') or []) or 'no memo produced'}")
        _save_run(final, None)
        return 1
    markdown = memo_to_markdown(
        memo,
        final.get("evidence") or {},
        final.get("analysis"),
        final.get("critic_reports"),
        status,
    )
    if out:
        Path(out).write_text(markdown, encoding="utf-8")
        print(f"\nMemo written to {out} (status: {status})")
    else:
        print("\n" + markdown)
    _save_run(final, markdown)
    return 0


def _cmd_history(ticker: str | None, show: str | None, limit: int) -> int:
    from finsight.storage import RunStore

    store = RunStore.from_settings(get_settings())
    try:
        if show:
            record = store.get(show)
            if record is None:
                print(f"No saved run with id {show}")
                return 1
            print(record.memo_markdown or f"No memo (status {record.status}): {record.errors}")
            return 0
        runs = store.recent(limit=limit, ticker=ticker)
        if not runs:
            print("No saved runs yet. Run `finsight research TICKER` first.")
            return 0
        print(f"{'run id':<14}{'when (UTC)':<18}{'ticker':<8}{'status':<25}{'verified':<10}")
        for r in runs:
            verified = f"{r.claims_verified}/{r.claims_total}"
            print(
                f"{r.run_id:<14}{r.created_at:%Y-%m-%d %H:%M}  {r.ticker:<8}"
                f"{r.status:<25}{verified:<10}"
            )
        return 0
    finally:
        store.close()


async def _mcp_check(ticker: str) -> int:
    from finsight.mcp_client import ResearchToolClient  # imported lazily: starts subprocesses

    end = date.today()
    async with ResearchToolClient.stdio() as client:
        for server, tools in (await client.list_tools()).items():
            print(f"MCP server '{server}': {', '.join(tools)}")
        try:
            company = await client.lookup_company(ticker)
        except DataSourceError as exc:
            print(f"lookup_company: {exc.message}")
            return 1
        print(f"lookup_company -> {company.name} (CIK {company.cik})")
        calls = {
            "list_recent_filings": client.recent_filings(company.ticker, limit=5),
            "get_financial_facts": client.financial_facts(company.ticker),
            "get_daily_prices": client.daily_prices(company.ticker, end - timedelta(days=365), end),
            "get_management_commentary": client.management_commentary(company.ticker),
        }
        for name, call in calls.items():
            try:
                result = await call
            except DataSourceError as exc:
                print(f"{name} -> unavailable: {exc.message}")
                continue
            print(f"{name} -> {_describe(result)}")
    return 0


def _describe(result: object) -> str:
    from finsight.data import CommentaryResult, FactsBundle, PriceBundle

    if isinstance(result, list):
        return f"{len(result)} filings"
    if isinstance(result, FactsBundle):
        return f"{len(result.facts)} facts from {len(result.evidence)} filings"
    if isinstance(result, PriceBundle):
        return f"{len(result.series.points)} daily prices"
    if isinstance(result, CommentaryResult):
        if not result.available:
            return f"unavailable: {result.reason}"
        flagged = [e.evidence_id for e in result.evidence if e.injection_flags]
        note = f", {len(flagged)} flagged for possible prompt injection" if flagged else ""
        return f"{len(result.evidence)} passages{note}"
    return type(result).__name__


def _cmd_eval(out: str) -> int:
    from pathlib import Path

    from finsight.evals.runner import run_evals, write_report

    report = asyncio.run(run_evals(get_settings()))
    md, js = write_report(report, Path(out))
    print(report.to_markdown())
    print(f"Report written to {md} and {js}")
    return 0 if report.passed else 1


def _cmd_ui(port: int) -> int:
    import subprocess
    from pathlib import Path

    app = Path(__file__).parent / "ui" / "app.py"
    cmd = [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        str(app),
        "--client.toolbarMode",
        "minimal",  # no "Deploy" button
        "--browser.gatherUsageStats",
        "false",
        "--server.headless",
        "true",  # skips Streamlit's first-run email prompt
        "--server.port",
        str(port),
    ]
    print(
        f"Starting the dashboard. Open http://localhost:{port} in your browser "
        "(press Ctrl+C here to stop)."
    )
    try:
        return subprocess.call(cmd)  # noqa: S603  (fixed command, no user-controlled shell)
    except KeyboardInterrupt:  # Ctrl+C is the normal way to stop it: no traceback
        print("\nDashboard stopped.")
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="finsight", description="FinSight AI research analyst")
    parser.add_argument("--version", action="version", version=f"finsight {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("info", help="show the active configuration (secrets are never printed)")
    sub.add_parser("demo-check", help="load and validate the bundled demo fixture")
    fetch = sub.add_parser("fetch", help="fetch filings, facts, prices and commentary")
    fetch.add_argument("ticker", help="e.g. AAPL (or DEMO in demo mode)")
    analyze_cmd = sub.add_parser("analyze", help="compute metrics and risk flags")
    analyze_cmd.add_argument("ticker", help="e.g. AAPL (or DEMO in demo mode)")
    research = sub.add_parser("research", help="run the multi-agent workflow, write a memo")
    research.add_argument("ticker", help="e.g. AAPL (or DEMO in demo mode)")
    research.add_argument("--out", help="write the memo to this Markdown file")
    mcp_check = sub.add_parser("mcp-check", help="run the MCP servers and call each tool")
    mcp_check.add_argument("ticker", help="e.g. AAPL (or DEMO in demo mode)")
    history = sub.add_parser("history", help="list saved research runs or show one memo")
    history.add_argument("--ticker", help="only runs for this ticker")
    history.add_argument("--show", metavar="RUN_ID", help="print the saved memo of one run")
    history.add_argument("--limit", type=int, default=20)
    ev = sub.add_parser("eval", help="run the evaluation suite and write a report")
    ev.add_argument("--out", default="eval_results", help="folder for the report files")
    ui = sub.add_parser("ui", help="open the Streamlit dashboard in your browser")
    ui.add_argument("--port", type=int, default=8501)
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
    if args.command == "analyze":
        return _cmd_analyze(args.ticker)
    if args.command == "research":
        return asyncio.run(_research(args.ticker, args.out))
    if args.command == "history":
        return _cmd_history(args.ticker, args.show, args.limit)
    if args.command == "eval":
        return _cmd_eval(args.out)
    if args.command == "ui":
        return _cmd_ui(args.port)
    if args.command == "mcp-check":
        return asyncio.run(_mcp_check(args.ticker))
    return _cmd_demo_check()


if __name__ == "__main__":
    raise SystemExit(main())

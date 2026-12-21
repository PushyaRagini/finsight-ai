"""The MCP client that research agents use to call FinSight's MCP servers.

It hides MCP plumbing behind plain async methods that return validated domain models,
and it does **not** trust what servers send back:

* results are re-validated against the Pydantic schemas,
* evidence for the wrong ticker is rejected,
* every excerpt is sanitised and scanned for prompt-injection patterns, and the findings
  are attached to the evidence as ``injection_flags``.

Two ways to connect:

* ``ResearchToolClient.in_process(sources)``  servers run inside this process (fast; used by
  the app and tests),
* ``ResearchToolClient.stdio()``  each server is launched as a subprocess speaking MCP over
  stdin/stdout, exactly as an external MCP host would run it.
"""

from __future__ import annotations

import os
import sys
from contextlib import AsyncExitStack
from datetime import date
from pathlib import Path
from typing import Any, TypeVar

from mcp import Client, StdioServerParameters
from mcp.client.stdio import get_default_environment
from mcp.server.mcpserver import MCPServer
from pydantic import BaseModel, ValidationError

from finsight.data.base import FILING_FORMS, CommentaryResult, FactsBundle, PriceBundle
from finsight.data.errors import DataUnavailableError, UpstreamError
from finsight.data.factory import DataSources
from finsight.logging_config import get_logger
from finsight.mcp_servers import SERVER_NAMES, create_servers
from finsight.mcp_servers.commentary_server import CommentaryResponse
from finsight.mcp_servers.common import ErrorCode, ToolError
from finsight.mcp_servers.market_server import PricesResponse
from finsight.mcp_servers.sec_server import CompanyResponse, FactsResponse, FilingsResponse
from finsight.models import Company, Evidence
from finsight.security import sanitize_untrusted, scan_for_injection

log = get_logger("mcp.client")

R = TypeVar("R", bound=BaseModel)
ServerSpec = MCPServer | StdioServerParameters

# Variables a stdio server may inherit. LLM keys are deliberately excluded: the data servers
# never need them (least privilege).
_PASS_THROUGH_PREFIXES = ("FINSIGHT_",)
_PASS_THROUGH_EXACT = (
    "HTTPS_PROXY",
    "HTTP_PROXY",
    "NO_PROXY",
    "https_proxy",
    "http_proxy",
    "no_proxy",
    "SSL_CERT_FILE",
    "SSL_CERT_DIR",
    "REQUESTS_CA_BUNDLE",
)
_NEVER_PASS = (
    "ANTHROPIC_API_KEY",
    "FINSIGHT_ANTHROPIC_API_KEY",
    "FINSIGHT_OPENAI_COMPATIBLE_API_KEY",
)


def stdio_environment() -> dict[str, str]:
    env = get_default_environment()
    for key, value in os.environ.items():
        if key in _NEVER_PASS:
            continue
        if key.startswith(_PASS_THROUGH_PREFIXES) or key in _PASS_THROUGH_EXACT:
            env[key] = value
    return env


def harden_evidence(item: Evidence, expected_ticker: str | None = None) -> Evidence:
    """Sanitise an excerpt and attach prompt-injection flags. Rejects wrong-ticker items."""
    if expected_ticker and item.ticker != expected_ticker:
        raise UpstreamError(
            "mcp", f"server returned evidence for {item.ticker}, expected {expected_ticker}"
        )
    if not item.excerpt:
        return item
    clean = sanitize_untrusted(item.excerpt)
    flags = tuple(sorted({f.rule for f in scan_for_injection(item.excerpt)}))
    if flags:
        log.warning(
            "possible prompt injection in %s: %s",
            item.evidence_id,
            ", ".join(flags),
            extra={"ticker": item.ticker},
        )
    return item.model_copy(update={"excerpt": clean, "injection_flags": flags})


def _raise_tool_error(server: str, error: ToolError | None) -> None:
    message = error.message if error else "unknown error"
    if error and error.code is ErrorCode.UNAVAILABLE:
        raise DataUnavailableError(server, message)
    raise UpstreamError(server, message)


class ResearchToolClient:
    def __init__(self, servers: dict[str, ServerSpec], *, timeout_seconds: float = 60.0):
        missing = set(SERVER_NAMES) - servers.keys()
        if missing:
            raise ValueError(f"missing MCP servers: {sorted(missing)}")
        self._specs = servers
        self._timeout = timeout_seconds
        self._clients: dict[str, Client] = {}
        self._stack: AsyncExitStack | None = None

    # -- construction ------------------------------------------------------------------
    @classmethod
    def in_process(cls, sources: DataSources) -> ResearchToolClient:
        return cls(dict(create_servers(sources)))

    @classmethod
    def stdio(cls, cwd: Path | None = None) -> ResearchToolClient:
        env = stdio_environment()
        return cls(
            {
                name: StdioServerParameters(
                    command=sys.executable,
                    args=["-m", "finsight.mcp_servers", name],
                    env=env,
                    cwd=cwd or Path.cwd(),
                )
                for name in SERVER_NAMES
            }
        )

    async def __aenter__(self) -> ResearchToolClient:
        self._stack = AsyncExitStack()
        try:
            for name, spec in self._specs.items():
                client = Client(spec, read_timeout_seconds=self._timeout)
                self._clients[name] = await self._stack.enter_async_context(client)
        except BaseException:
            await self._stack.aclose()
            raise
        return self

    async def __aexit__(self, *exc: object) -> None:
        if self._stack:
            await self._stack.aclose()
        self._clients.clear()

    # -- generic call ------------------------------------------------------------------
    async def list_tools(self) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for name, client in self._clients.items():
            out[name] = [t.name for t in (await client.list_tools()).tools]
        return out

    async def _call(self, server: str, tool: str, args: dict[str, Any], model: type[R]) -> R:
        client = self._clients.get(server)
        if client is None:
            raise RuntimeError("use 'async with ResearchToolClient(...)' before calling tools")
        log.info("MCP call %s.%s", server, tool, extra={"tool": f"{server}.{tool}"})
        try:
            result = await client.call_tool(tool, args)
        except Exception as exc:  # transport / protocol failure
            raise UpstreamError(server, f"MCP call {tool} failed: {type(exc).__name__}") from exc
        if result.is_error:
            text = " ".join(getattr(c, "text", "") for c in result.content)[:500]
            raise UpstreamError(server, f"tool {tool} error: {text}")
        try:
            return model.model_validate(result.structured_content or {})
        except ValidationError as exc:
            raise UpstreamError(server, f"tool {tool} returned an invalid result") from exc

    # -- typed tool wrappers -----------------------------------------------------------
    async def lookup_company(self, ticker: str) -> Company:
        r = await self._call("sec", "lookup_company", {"ticker": ticker}, CompanyResponse)
        if not r.ok or r.company is None:
            _raise_tool_error("sec", r.error)
        assert r.company is not None  # for the type checker; guarded above
        return r.company

    async def recent_filings(
        self, ticker: str, forms: tuple[str, ...] = FILING_FORMS, limit: int = 10
    ) -> list[Evidence]:
        r = await self._call(
            "sec",
            "list_recent_filings",
            {"ticker": ticker, "forms": list(forms), "limit": limit},
            FilingsResponse,
        )
        if not r.ok:
            _raise_tool_error("sec", r.error)
        return [harden_evidence(e, ticker.upper()) for e in r.filings]

    async def financial_facts(self, ticker: str) -> FactsBundle:
        r = await self._call("sec", "get_financial_facts", {"ticker": ticker}, FactsResponse)
        if not r.ok:
            _raise_tool_error("sec", r.error)
        evidence = [harden_evidence(e, ticker.upper()) for e in r.evidence]
        known = {e.evidence_id for e in evidence}
        dangling = {f.evidence_id for f in r.facts} - known
        if dangling:
            raise UpstreamError("sec", f"facts cite evidence not returned: {sorted(dangling)}")
        return FactsBundle(facts=r.facts, evidence=evidence)

    async def daily_prices(self, ticker: str, start: date, end: date) -> PriceBundle:
        r = await self._call(
            "market",
            "get_daily_prices",
            {"ticker": ticker, "start": start.isoformat(), "end": end.isoformat()},
            PricesResponse,
        )
        if not r.ok or r.series is None or r.evidence is None:
            _raise_tool_error("market", r.error)
        assert r.series is not None and r.evidence is not None
        if r.series.evidence_id != r.evidence.evidence_id:
            raise UpstreamError("market", "price series does not match its evidence")
        return PriceBundle(series=r.series, evidence=harden_evidence(r.evidence, ticker.upper()))

    async def management_commentary(self, ticker: str) -> CommentaryResult:
        r = await self._call(
            "commentary", "get_management_commentary", {"ticker": ticker}, CommentaryResponse
        )
        if not r.ok:
            _raise_tool_error("commentary", r.error)
        if not r.available:
            return CommentaryResult(
                available=False, reason=r.unavailable_reason or "commentary unavailable"
            )
        return CommentaryResult(
            available=True, evidence=[harden_evidence(e, ticker.upper()) for e in r.passages]
        )

# Phase 2 — Data clients

## 1. What was built
The "research assistants' library card": code that fetches real data from free public
sources, politely and reliably, and turns it into the Evidence and FinancialFact records
from Phase 1.

* `data/http.py` — shared HTTP client: rate limiting, retries, caching, logging.
* `data/sec.py` — SEC EDGAR: company lookup, recent 10-K/10-Q/8-K, XBRL financial facts.
* `data/market.py` — daily prices from Stooq.
* `data/commentary.py` — management commentary: your own transcripts, else the SEC-filed
  earnings press release (8-K Exhibit 99.1), else a clear "unavailable" reason.
* `data/demo_sources.py` — the same interfaces backed by the synthetic fixture.
* `data/factory.py` — picks demo or live sources from the settings.
* `finsight fetch TICKER` — try every source from the terminal.

## 2. In plain language
Each source is like a library with house rules. The SEC asks you to say who you are and not
to send more than 10 requests a second, so every request carries a name and contact email
and waits its turn. If the library is busy, we wait and try again a few times. Anything we
already borrowed today is kept on a shelf (the cache) so we don't ask twice. If a book
truly isn't there, for example no transcript, we write that down instead of making
something up.

## 3. Technical architecture
* **Protocols** (`data/base.py`): `SecDataSource`, `MarketDataSource`, `CommentarySource`.
  Live and demo classes implement them; agents will depend only on the protocols.
* **HttpClient**: `httpx.Client` + `tenacity.Retrying` (retry on transport errors, 429 and
  5xx, exponential backoff with jitter, `Retry-After` honoured and capped at 30 s) +
  `RateLimiter` (thread-safe, per source) + `ResponseCache` (SQLite, TTL, new connection per
  call so it is thread-safe). 404 → `DataUnavailableError`; other failures →
  `UpstreamError` after retries.
* **XBRL normalisation**: each canonical metric maps to several us-gaap tags in priority
  order. Annual values come only from 10-Ks with 52–53-week durations; quarterly values only
  from 10-Qs with 13–14-week durations (cumulative year-to-date values are dropped). For
  duplicates the higher-priority tag wins, then the most recently filed value
  (restatements). Each fact cites an XBRL evidence item whose URL is the filing's index page.
* **Secrets**: the Stooq key is sent as a query parameter but cached under a key-free URL,
  never appears in citations, and is masked in logs by the Phase 1 redaction filter.

## 4. Why this design
* One HTTP layer means politeness and resilience are implemented and tested once.
* Typed errors let agents distinguish "nothing exists" from "the service failed", so a memo
  can say "no transcript available" rather than crash.
* Protocols make demo mode, tests and future providers drop-in replacements.
* Transcripts are often copyrighted, so we only use sources that are clearly permitted.

## 5. Important files and functions
| File | What to look at |
|---|---|
| `src/finsight/data/http.py` | `HttpClient.get_bytes`, `_wait`, `_fetch_once` |
| `src/finsight/data/sec.py` | `CONCEPTS`, `SecEdgarClient._select_rows`, `_period_kind` |
| `src/finsight/data/market.py` | `parse_stooq_csv`, `StooqClient.daily_prices` |
| `src/finsight/data/commentary.py` | `SecEarningsReleaseSource`, `ChainedCommentarySource` |
| `src/finsight/data/factory.py` | `build_data_sources` |

## 6. How to explain it in an interview
"All external I/O goes through one client that enforces the SEC's fair-access rules with a
thread-safe rate limiter, retries transient failures with jittered exponential backoff and
`Retry-After`, and caches in SQLite. XBRL data is messy, so I normalise it: tag priority
lists, duration checks to separate annual, quarterly and year-to-date values, and
latest-filed-wins for restatements. Sources sit behind protocols, so demo fixtures, mocks and
live APIs are interchangeable, and 'unavailable' is a typed outcome the agents can report
honestly."

## Verified results (build container, 2026-12-21)
* `uv run pytest` → 85 passed (1 live test deselected by default).
* `uv run pytest -m network` with a SEC User-Agent → 1 passed (real SEC EDGAR call for AAPL).
* `ruff check`, `ruff format --check`, `mypy --strict` → no issues.
* Manual live run of `finsight fetch` returned filings, five years of XBRL facts and the
  earnings release for AAPL, MSFT and JPM.

## Known limitations
* **Prices were not tested live.** Stooq now requires a free API key and showed a
  browser-verification page to this build server. The parser and error handling are tested
  with sample data; with your own key it may work from your Mac. If not, another free
  provider can be added behind the same `MarketDataSource` interface.
* Fiscal years are named after the calendar year they end in, which matches most companies.
* The earnings-release exhibit is found by file name (`ex99…1`), a heuristic that worked for
  AAPL, MSFT and JPM.

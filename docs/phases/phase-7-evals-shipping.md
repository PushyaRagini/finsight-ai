# Phase 7 — Evaluation, storage and shipping

> **Update (2026-12-21):** to keep this a lean portfolio project, the PostgreSQL option
> described below (psycopg extra, compose profile, CI database service) was later removed.
> Run history uses SQLite only; SQLAlchemy keeps a server database a small change.

## 1. What was built
* **Run history** (`storage.py`): every research run is saved with its status, Critic
  summary and memo (Markdown and JSON). SQLite by default; PostgreSQL through
  `FINSIGHT_DATABASE_URL` and the optional `postgres` extra (psycopg 3). Available in
  `finsight history` and the dashboard's "Past runs" panel.
* **Evaluation suite** (`evals/`, `finsight eval`):
  * Critic eval: plants one known error at a time in a verified memo (7 error types,
    56 trials) and measures recall and false positives, plus one *known blind spot*
    that is measured and reported, not hidden.
  * End-to-end scenarios: normal, a writer that repeats its mistake, no transcript,
    price outage, unknown and malformed tickers, scored for status, citation accuracy,
    metric accuracy, unsupported claims, injection resistance and labelling.
* **Integration test** running the full graph against the MCP servers as real
  subprocesses over stdio.
* **Docker**: multi-stage `Dockerfile` (uv, locked dependencies, non-root user, health
  check, no secrets in the image) and `docker-compose.yml` with an optional PostgreSQL
  profile.
* **CI**: tests now run against a PostgreSQL service; the eval suite runs on every push;
  a second job builds the Docker image and smoke-tests it. Nothing is pushed or deployed.
* The finished README.

## 2. In plain language
Three things to make the project trustworthy and easy to run. First, it remembers past
research so you can reopen an old memo. Second, it tests itself: we deliberately slip
mistakes into a memo and count how many the fact-checker catches, and we run the whole
system through bad situations (missing data, a stubborn writer, a fake ticker) to check it
fails safely. Third, it's packaged: one `docker compose up` runs it anywhere.

## 3. Technical architecture
* `RunStore` wraps a SQLAlchemy 2.1 engine with one `research_runs` table, created with
  `create_all`. `postgresql://` URLs are normalised to the psycopg 3 driver.
* `evaluate_critic` mutates claims through Pydantic copies, re-validates the memo, runs
  `check_claims`, and counts false positives on untouched claims (excluding
  interpretations that depend on the broken one).
* Scenarios inject faults with `dataclasses.replace` on the data sources (a market source
  that raises `UpstreamError`, an unavailable commentary source) or a custom writer.
* `EvalReport.passed` requires 100% recall on targeted errors, zero false positives, and
  every scenario meeting its expectations. `finsight eval` exits 1 otherwise, so CI fails.
* The image installs dependencies from `uv.lock` in a build stage and copies only the
  virtual environment into a slim runtime stage.

## 4. Why this design
* Planted-error evals give a measurable answer to "does the Critic work?", and a test
  checks that the eval itself fails when the Critic is disabled.
* Reporting a known blind spot is more credible than a perfect score.
* SQLite needs no setup for a beginner; PostgreSQL is one URL away for a server setup.
* Building the image in CI catches Dockerfile breakage without publishing anything.

## 5. Important files and functions
| File | What to look at |
|---|---|
| `src/finsight/storage.py` | `RunStore.save`, `recent`, `get`, `normalize_url` |
| `src/finsight/evals/critic.py` | `MUTATIONS`, `evaluate_critic` |
| `src/finsight/evals/pipeline.py` | `SCENARIOS`, `score`, `run_scenario` |
| `src/finsight/evals/runner.py` | `run_evals`, `EvalReport.passed`, `to_markdown` |
| `Dockerfile`, `docker-compose.yml` | build and run |
| `.github/workflows/ci.yml` | `test` (with PostgreSQL) and `docker` jobs |

## 6. How to explain it in an interview
"I evaluate the grounding layer with fault injection: plant a known error, such as a
fabricated citation or a wrong percentage, and check the Critic catches it with no false
positives on the untouched claims. I also report a known blind spot, wording that flips
direction, because the checks verify numbers, not semantics. End-to-end scenarios inject
source outages and a stubborn writer to prove graceful degradation. Everything runs in CI,
including PostgreSQL integration tests and a Docker build smoke test."

## Verified results (build container, 2026-12-21)
* `uv run pytest` → 205 passed, 1 skipped (the PostgreSQL test, which needs
  `TEST_POSTGRES_URL`), 1 live SEC test deselected. With a local PostgreSQL 16 server the
  storage tests passed against it too (4 passed).
* `finsight eval` → PASS: 56/56 planted errors caught, 0 false positives; blind spot
  caught 0 of 2; all 6 scenarios as expected ([report](../eval-report.md)).
* Docker: built the image here and ran it: health check `healthy`, runs as user
  `finsight`, a demo research run saved to history, and the dashboard completed a run in
  a headless browser. `docker compose --profile postgres` saved a run into PostgreSQL.
  The build in this sandbox needed its network proxy's certificate added through a
  temporary copy of the Dockerfile; the committed Dockerfile is unchanged by that.
* `ruff format --check`, `ruff check`, `mypy --strict` → no issues.

## Not tested
* Live Claude, live prices, and `finsight eval` with a real model.
* The image on Apple Silicon (built here for x86-64 only).

## Known limitations
* The image is about 1.1 GB, mostly pandas, pyarrow and Streamlit.
* No schema migrations (Alembic) yet; fine for one table.

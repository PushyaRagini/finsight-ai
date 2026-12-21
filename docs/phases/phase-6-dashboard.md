# Phase 6 — Streamlit dashboard

## 1. What was built
* `finsight ui`: a Streamlit dashboard (`src/finsight/ui/app.py`) with:
  * ticker search in the sidebar, plus the active data mode and model;
  * a live agent-progress table that updates as each agent finishes;
  * headline metrics (latest fiscal year growth and margins, last close, 1-year return, P/E);
  * tabs for **Memo** (Markdown and JSON download), **Metrics & charts** (price line,
    revenue and net income bars, margin trends, a filterable table of every metric with
    formula and sources, risk flags), **Bull vs bear**, **Citations** (numbered sources
    with links, and the passages excluded as possible prompt injection), **Critic**
    (each review round and every rejected claim) and **Agents** (status, timing, data gaps).
* `src/finsight/ui/view.py`: pure functions that turn the workflow's final state into
  tables and Plotly charts.
* `citation_numbering()` in `report.py`, shared by the memo and the dashboard so source
  numbers always agree.

## 2. In plain language
This is the screen. You type a ticker and press a button. You watch the seven agents tick
off one by one, then see the key numbers, charts, the memo, the arguments for and
against, every source with a link, and what the fact-checker caught. You can download
the memo. Nothing on screen is calculated twice: the dashboard shows exactly what the
workflow produced.

## 3. Technical architecture
* The page calls the same `stream_research()` async generator as the CLI, inside
  `asyncio.run`, and redraws an `st.empty()` placeholder after each agent's update.
* The final state is stored in `st.session_state`, so clicking tabs or download buttons
  (each of which reruns the Streamlit script) does not re-run the research.
* `view.py` has no Streamlit calls: it returns pandas DataFrames and Plotly figures, so it
  is unit-tested directly. The app is tested with Streamlit's `AppTest` harness.
* Values are formatted with `display_value`, the same function the memo writer uses.

## 4. Why this design
* One workflow, two front ends (CLI and web): no logic is duplicated in the UI.
* Keeping view logic pure keeps the Streamlit script thin and the behaviour testable
  without a browser.
* Charts follow simple rules: one y-axis per chart, a zero baseline for margins, a
  consistent colour per series, legends for multi-series charts, and every charted value
  also appears in a table.
* Streamlit's "Deploy" button is hidden, because publishing anything is your decision.

## 5. Important files and functions
| File | What to look at |
|---|---|
| `src/finsight/ui/app.py` | `sidebar`, `_run` (live progress), `show_results` (tabs) |
| `src/finsight/ui/view.py` | `agent_table`, `headline_metrics`, `metrics_table`, `price_chart`, `revenue_chart`, `margin_chart`, `citations_table`, `critic_rounds` |
| `src/finsight/report.py` | `citation_numbering` |
| `.streamlit/config.toml` | hides the Deploy button, turns off usage stats |

## 6. How to explain it in an interview
"The dashboard is a thin Streamlit layer over the same async event stream the CLI uses,
so agent progress updates live. Results live in session state so Streamlit's rerun model
doesn't repeat expensive research. All table and chart construction is in pure functions
returning DataFrames and Plotly figures, unit-tested on a real demo run, and the page
itself is tested headless with Streamlit's AppTest."

## Verified results (build container, 2026-12-21)
* `uv run pytest` → 195 passed (1 live SEC test deselected). That includes 5 view tests
  and 4 headless app tests (start page, full demo run, invalid ticker, unknown ticker).
* `ruff format --check`, `ruff check`, `mypy --strict` → no issues.
* Ran the real Streamlit server and drove it with a headless Chromium browser: the demo
  run completed and the tabs, charts and tables rendered. With `finsight ui`, no Deploy
  button is shown.

## Not tested
* Live data or a live Claude run in the dashboard (same reasons as Phase 5).
* Phone-sized screens and Streamlit's dark theme were not checked.

## Known limitations
* One research run at a time per browser tab; a run can't be cancelled mid-way.
* Results are not saved between sessions (run history storage is planned for Phase 7).

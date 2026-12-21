"""Run the Streamlit script headless with Streamlit's own test harness."""

from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import finsight.ui

APP = str(Path(finsight.ui.__file__).parent / "app.py")


@pytest.fixture
def app() -> AppTest:
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    return at


def test_start_page_shows_demo_banner_and_prompt(app: AppTest) -> None:
    assert not app.exception
    assert any("SYNTHETIC" in i.value for i in app.info)
    assert app.sidebar.text_input[0].value == "DEMO"
    assert not app.tabs


def test_running_demo_shows_every_section(app: AppTest) -> None:
    app.sidebar.button[0].click().run()
    assert not app.exception
    assert [s.value for s in app.success] == ["Published: the Critic verified every claim."]
    assert {m.label for m in app.metric} >= {"Revenue growth", "Gross margin", "P/E"}
    assert [t.label for t in app.tabs] == [
        "Memo",
        "Metrics & charts",
        "Bull vs bear",
        "Citations",
        "Critic",
        "Agents",
    ]
    assert app.session_state["result"]["status"] == "published"
    # results survive a rerun (e.g. after clicking a download button)
    app.run()
    assert [t.label for t in app.tabs][0] == "Memo"


def test_invalid_ticker_is_rejected(app: AppTest) -> None:
    app.sidebar.text_input[0].set_value("not a ticker")
    app.sidebar.button[0].click().run()
    assert any("doesn't look like a ticker" in e.value for e in app.sidebar.error)
    assert "result" not in app.session_state


def test_unknown_ticker_shows_failure(app: AppTest) -> None:
    app.sidebar.text_input[0].set_value("ZZZZ")
    app.sidebar.button[0].click().run()
    assert not app.exception
    assert any("No memo" in e.value for e in app.error)


def test_saved_runs_can_be_reopened(app: AppTest) -> None:
    app.sidebar.button[0].click().run()
    history = app.sidebar.selectbox[0]
    assert len(history.options) == 1 and "DEMO" in history.options[0]
    history.select_index(0).run()
    app.sidebar.button[1].click().run()  # "Open"
    assert not app.exception
    assert any(s.value.startswith("Saved run: Demo Analytics Corp.") for s in app.subheader)

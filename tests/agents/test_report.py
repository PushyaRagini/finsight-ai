import subprocess
from pathlib import Path

import pytest

from finsight.agents import run_research
from finsight.cli import main
from finsight.config import Settings
from finsight.report import memo_to_markdown


async def test_markdown_memo_has_labels_sources_and_demo_banner() -> None:
    final = await run_research("DEMO", settings=Settings())
    md = memo_to_markdown(
        final["memo"],
        final["evidence"],
        final["analysis"],
        final["critic_reports"],
        final["status"],
    )
    assert "DEMO MODE" in md
    for tag in ("Fact", "Calculation", "Interpretation"):
        assert f"*{tag}*:" in md
    assert "demo://" in md  # numbered sources with their URLs
    assert "It is not investment advice" in md


def test_cli_research_writes_memo(tmp_path: Path) -> None:
    out = tmp_path / "memo.md"
    assert main(["research", "DEMO", "--out", str(out)]) == 0
    assert "Demo Analytics Corp." in out.read_text(encoding="utf-8")


def test_cli_research_bad_ticker_returns_error() -> None:
    assert main(["research", "ZZZZ"]) == 1


def test_cli_ui_launches_streamlit(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []
    monkeypatch.setattr(subprocess, "call", lambda cmd: calls.append(cmd) or 0)
    assert main(["ui", "--port", "8600"]) == 0
    [cmd] = calls
    assert cmd[1:4] == ["-m", "streamlit", "run"] and cmd[4].endswith("ui/app.py")
    assert cmd[-2:] == ["--server.port", "8600"]

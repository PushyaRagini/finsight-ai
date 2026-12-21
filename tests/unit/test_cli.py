import json

import pytest

from finsight.cli import main


def test_info_prints_safe_summary(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-not-a-real-key-123456")
    assert main(["info"]) == 0
    out = capsys.readouterr().out
    assert "sk-ant-test" not in out
    assert json.loads(out)["anthropic_api_key_set"] is True


def test_demo_check(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["demo-check"]) == 0
    out = capsys.readouterr().out
    assert "SYNTHETIC" in out and "Demo Analytics Corp." in out


def test_bad_config_exits_cleanly(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FINSIGHT_DEMO_MODE", "false")
    assert main(["info"]) == 2
    assert "Configuration error" in capsys.readouterr().err


def test_fetch_demo(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["fetch", "DEMO"]) == 0
    out = capsys.readouterr().out
    assert "DEMO (synthetic data)" in out and "Revenue FY2025" in out
    assert "Management commentary:" in out


def test_fetch_real_ticker_in_demo_mode_explains(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["fetch", "AAPL"]) == 1
    assert "turn off demo mode" in capsys.readouterr().out


def test_mcp_check_demo(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["mcp-check", "DEMO"]) == 0
    out = capsys.readouterr().out
    assert "MCP server 'sec'" in out and "1 flagged for possible prompt injection" in out


def test_analyze_demo(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["analyze", "DEMO"]) == 0
    out = capsys.readouterr().out
    assert "Gross margin FY2025" in out and "60.0%" in out and "[DEMO DATA]" in out

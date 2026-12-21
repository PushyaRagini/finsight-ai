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

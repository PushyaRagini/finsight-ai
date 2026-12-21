import pytest
from pydantic import ValidationError

from finsight.config import LLMProvider, Settings


def test_defaults_to_demo_mode_without_keys() -> None:
    s = Settings()
    assert s.demo_mode is True
    assert s.llm_provider is LLMProvider.DEMO
    assert s.anthropic_api_key is None


def test_reads_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINSIGHT_MAX_REVISION_LOOPS", "3")
    monkeypatch.setenv("FINSIGHT_LOG_LEVEL", "debug")
    s = Settings()
    assert s.max_revision_loops == 3
    assert s.log_level == "DEBUG"


def test_live_mode_requires_sec_user_agent_and_key() -> None:
    with pytest.raises(ValidationError) as err:
        Settings(demo_mode=False, llm_provider=LLMProvider.ANTHROPIC)
    msg = str(err.value)
    assert "FINSIGHT_SEC_USER_AGENT" in msg
    assert "ANTHROPIC_API_KEY" in msg


def test_live_mode_ok_when_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-not-a-real-key-123456")
    s = Settings(
        demo_mode=False,
        llm_provider=LLMProvider.ANTHROPIC,
        sec_user_agent="FinSightTest test@example.com",
    )
    assert s.anthropic_api_key is not None


def test_secrets_never_appear_in_repr_or_summary(monkeypatch: pytest.MonkeyPatch) -> None:
    secret = "sk-ant-test-not-a-real-key-123456"
    monkeypatch.setenv("ANTHROPIC_API_KEY", secret)
    s = Settings()
    assert secret not in repr(s)
    assert secret not in str(s.public_summary())
    assert s.public_summary()["anthropic_api_key_set"] is True


def test_database_url_credentials_hidden_and_validated() -> None:
    s = Settings(database_url="postgresql://user:pw@db.internal:5432/finsight")
    assert "pw" not in str(s.public_summary()["database_url"])
    with pytest.raises(ValidationError):
        Settings(database_url="mysql://x")


def test_rejects_bad_values() -> None:
    with pytest.raises(ValidationError):
        Settings(log_level="LOUD")
    with pytest.raises(ValidationError):
        Settings(max_revision_loops=99)

"""Application settings, loaded from environment variables (and an optional .env file).

Secrets are stored as ``SecretStr`` so they never appear in logs, reprs or tracebacks.
Demo mode is ON by default, so the app runs without any paid API key.
"""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class LLMProvider(StrEnum):
    """Which language model backend the agents use."""

    ANTHROPIC = "anthropic"
    OPENAI_COMPATIBLE = "openai_compatible"  # optional alternative provider
    DEMO = "demo"  # deterministic offline stand-in, no API calls


class Settings(BaseSettings):
    """All runtime configuration for FinSight AI."""

    model_config = SettingsConfigDict(
        env_prefix="FINSIGHT_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- Mode -----------------------------------------------------------------
    demo_mode: bool = Field(
        default=True,
        description="Use bundled, clearly labelled fixture data instead of live APIs.",
    )

    # --- LLM ------------------------------------------------------------------
    llm_provider: LLMProvider = LLMProvider.DEMO
    anthropic_api_key: SecretStr | None = Field(
        default=None,
        validation_alias="ANTHROPIC_API_KEY",  # the standard name used by Anthropic's SDK
    )
    anthropic_model: str = "claude-opus-5-5"
    anthropic_effort: str = Field(default="high", pattern=r"^(low|medium|high|xhigh|max)$")
    anthropic_fallbacks: bool = Field(
        default=True, description="Retry policy-declined requests on Anthropic's default fallback"
    )
    llm_max_tokens: int = Field(default=16000, ge=1024, le=64000)
    openai_compatible_api_key: SecretStr | None = None
    openai_compatible_base_url: str | None = None
    openai_compatible_model: str | None = None

    # --- SEC EDGAR ------------------------------------------------------------
    # The SEC asks every automated client to identify itself with a User-Agent
    # that contains a contact email: https://www.sec.gov/os/accessing-edgar-data
    sec_user_agent: str | None = None
    sec_max_requests_per_second: float = Field(default=5.0, gt=0, le=10)

    # --- Market data and transcripts ----------------------------------------------
    # Stooq gives free daily prices but needs a free key (from stooq.com, since 2026).
    stooq_api_key: SecretStr | None = None
    # Optional folder of transcripts you have the right to use (see docs/transcripts.md).
    transcripts_dir: Path | None = None

    # --- Infrastructure -------------------------------------------------------
    # Research run history. SQLite by default; PostgreSQL with
    # postgresql+psycopg://user:password@host:5432/dbname (install the `postgres` extra).
    database_url: str = "sqlite:///data/finsight.db"
    save_runs: bool = True
    cache_dir: Path = Path("data/cache")
    cache_ttl_seconds: int = Field(default=24 * 3600, ge=0)
    http_timeout_seconds: float = Field(default=20.0, gt=0)
    http_max_retries: int = Field(default=3, ge=0, le=10)
    log_level: str = "INFO"
    log_json: bool = False

    # --- Agent workflow -------------------------------------------------------
    max_revision_loops: int = Field(default=2, ge=0, le=5)
    demo_show_revision: bool = Field(
        default=True,
        description="In demo mode, the first draft contains one deliberately wrong number so "
        "the Critic's revision loop can be seen. Clearly labelled; never used in live mode.",
    )

    @field_validator("log_level")
    @classmethod
    def _normalise_log_level(cls, value: str) -> str:
        level = value.upper()
        if level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError(f"invalid log level: {value!r}")
        return level

    @field_validator("database_url")
    @classmethod
    def _check_database_url(cls, value: str) -> str:
        if not value.startswith(("sqlite:///", "postgresql://", "postgresql+psycopg://")):
            raise ValueError("database_url must be a sqlite:/// or postgresql:// URL")
        return value

    @model_validator(mode="after")
    def _check_live_mode_requirements(self) -> Settings:
        """Fail fast with a clear message when live mode is missing what it needs."""
        if self.demo_mode:
            return self
        problems: list[str] = []
        if not self.sec_user_agent or "@" not in self.sec_user_agent:
            problems.append(
                "FINSIGHT_SEC_USER_AGENT must be set to 'YourApp your-email@example.com' "
                "(the SEC requires a contact email)"
            )
        if self.llm_provider is LLMProvider.ANTHROPIC and self.anthropic_api_key is None:
            problems.append("ANTHROPIC_API_KEY is required when FINSIGHT_LLM_PROVIDER=anthropic")
        if self.llm_provider is LLMProvider.OPENAI_COMPATIBLE and not (
            self.openai_compatible_api_key and self.openai_compatible_model
        ):
            problems.append(
                "FINSIGHT_OPENAI_COMPATIBLE_API_KEY and FINSIGHT_OPENAI_COMPATIBLE_MODEL are "
                "required when FINSIGHT_LLM_PROVIDER=openai_compatible"
            )
        if problems:
            raise ValueError("Live mode is not configured:\n- " + "\n- ".join(problems))
        return self

    def public_summary(self) -> dict[str, object]:
        """A safe-to-print view of the settings (no secret values, only whether they are set)."""
        return {
            "demo_mode": self.demo_mode,
            "llm_provider": self.llm_provider.value,
            "anthropic_model": self.anthropic_model,
            "anthropic_api_key_set": self.anthropic_api_key is not None,
            "openai_compatible_api_key_set": self.openai_compatible_api_key is not None,
            "sec_user_agent_set": bool(self.sec_user_agent),
            "stooq_api_key_set": self.stooq_api_key is not None,
            "transcripts_dir": str(self.transcripts_dir) if self.transcripts_dir else None,
            "database_url": self.database_url.split("@")[-1],  # drop any credentials
            "max_revision_loops": self.max_revision_loops,
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings object (cached after the first call)."""
    return Settings()

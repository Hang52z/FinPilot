from decimal import Decimal
from functools import lru_cache
from typing import Literal

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

MIN_SECRET_LENGTH = 32


class Settings(BaseSettings):
    """Runtime configuration. Values come from environment variables (see .env.example)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    env: Literal["development", "test", "production"] = "development"
    database_url: str = "postgresql+psycopg://finpilot:finpilot@localhost:5432/finpilot"
    cors_origins: list[str] = []

    # Market data provider. Limits match the Tiingo Starter plan; change them here, not in code.
    tiingo_api_key: SecretStr | None = None
    tiingo_base_url: str = "https://api.tiingo.com"
    tiingo_max_requests_per_hour: int = 50
    tiingo_max_requests_per_day: int = 1000
    tiingo_max_symbols_per_month: int = 500
    tiingo_max_bytes_per_month: int = 1_000_000_000

    # SEC EDGAR filings and XBRL financial data. SEC requires a User-Agent naming the app and a
    # contact email, e.g. "FinPilot you@example.com"; without it, fundamentals are not fetched.
    # The request caps are our own safeguard, far below SEC's 10 requests/second fair-access limit.
    sec_user_agent: str | None = None
    sec_data_url: str = "https://data.sec.gov"
    sec_www_url: str = "https://www.sec.gov"
    sec_max_requests_per_hour: int = 600
    sec_max_requests_per_day: int = 5000

    # Accounts. AUTH_SECRET signs access tokens (`make secret`); changing it signs every device out.
    # Sign-up stays closed until REGISTRATION_OPEN=true; `make user` adds an account either way.
    auth_secret: SecretStr | None = None
    registration_open: bool = False
    access_token_minutes: int = 15
    session_days: int = 30  # a device unused this long signs in again
    rate_limit_per_minute: int = 300  # requests per signed-in user

    # Research assistant: any OpenAI-compatible chat completions API, e.g. a local Ollama at
    # http://host.docker.internal:11434/v1. Without a base URL and model, chat answers
    # llm_not_configured. Prices are US dollars per million tokens (0 for a local model).
    llm_base_url: str | None = None
    llm_model: str | None = None
    llm_api_key: SecretStr | None = None
    llm_timeout_seconds: float = 120.0
    llm_max_output_tokens: int = 2048
    llm_max_tool_rounds: int = 6
    # Tokens of earlier messages sent with each question; older messages are left out. Kept small
    # enough for an 8K context (Ollama's default) with the ~1.3K-token prompt and tool results.
    llm_history_tokens: int = 3000
    llm_input_price: Decimal = Decimal(0)
    llm_output_price: Decimal = Decimal(0)
    # Tokens per user and calendar month (UTC); chat answers ai_budget_exceeded beyond it.
    # None: no limit.
    llm_monthly_token_budget: int | None = None

    # Push notifications through Expo's service. An access token is needed only when "enhanced
    # push security" is on in the Expo project.
    expo_push_url: str = "https://exp.host/--/api/v2/push/send"
    expo_access_token: SecretStr | None = None

    @field_validator(
        "expo_access_token",
        "tiingo_api_key",
        "sec_user_agent",
        "auth_secret",
        "llm_base_url",
        "llm_model",
        "llm_api_key",
        "llm_monthly_token_budget",
        mode="before",
    )
    @classmethod
    def _blank_key_is_unset(cls, value: object) -> object:
        return None if value == "" else value

    @model_validator(mode="after")
    def _strong_secret_in_production(self) -> "Settings":
        secret = self.auth_secret.get_secret_value() if self.auth_secret else ""
        if self.env == "production" and len(secret) < MIN_SECRET_LENGTH:
            raise ValueError(f"AUTH_SECRET needs at least {MIN_SECRET_LENGTH} characters")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()

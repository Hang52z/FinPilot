from functools import lru_cache
from typing import Literal

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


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

    # The single account that may sign in. Create the hash and secret with `make password`.
    auth_username: str | None = None
    auth_password_hash: SecretStr | None = None
    auth_secret: SecretStr | None = None

    @field_validator(
        "tiingo_api_key",
        "sec_user_agent",
        "auth_username",
        "auth_password_hash",
        "auth_secret",
        mode="before",
    )
    @classmethod
    def _blank_key_is_unset(cls, value: object) -> object:
        return None if value == "" else value


@lru_cache
def get_settings() -> Settings:
    return Settings()

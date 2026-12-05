import tomllib
from pathlib import Path

import pytest

from app import __version__
from app.core.config import Settings


def test_version_matches_pyproject() -> None:
    pyproject = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text())
    assert pyproject["project"]["version"] == __version__


def test_settings_read_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENV", "production")
    monkeypatch.setenv("CORS_ORIGINS", '["https://example.com"]')
    monkeypatch.setenv("AUTH_SECRET", "s" * 32)

    settings = Settings(_env_file=None)

    assert settings.env == "production"
    assert settings.cors_origins == ["https://example.com"]


def test_blank_api_key_means_not_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TIINGO_API_KEY", "")
    assert Settings(_env_file=None).tiingo_api_key is None

    monkeypatch.setenv("TIINGO_API_KEY", "abc")
    key = Settings(_env_file=None).tiingo_api_key
    assert key is not None and key.get_secret_value() == "abc"
    assert "abc" not in repr(key)


def test_production_needs_a_strong_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENV", "production")
    for weak in ("", "short-secret"):
        monkeypatch.setenv("AUTH_SECRET", weak)
        with pytest.raises(ValueError, match="AUTH_SECRET"):
            Settings(_env_file=None)
    monkeypatch.setenv("ENV", "development")
    assert Settings(_env_file=None).auth_secret is not None  # any secret will do locally


def test_settings_reject_unknown_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENV", "staging")

    with pytest.raises(ValueError):
        Settings(_env_file=None)

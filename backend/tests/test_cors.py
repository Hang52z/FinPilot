import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import create_app


def allowed(origin: str) -> str | None:
    response = TestClient(create_app()).options(
        "/api/v1/health",
        headers={"Origin": origin, "Access-Control-Request-Method": "GET"},
    )
    value: str | None = response.headers.get("access-control-allow-origin")
    return value


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    def set_env(name: str, origins: str = "[]") -> None:
        monkeypatch.setenv("ENV", name)
        monkeypatch.setenv("AUTH_SECRET", "s" * 32)  # production requires a strong secret
        monkeypatch.setenv("CORS_ORIGINS", origins)
        get_settings.cache_clear()

    yield set_env
    get_settings.cache_clear()


def test_development_allows_any_local_port(env) -> None:  # type: ignore[no-untyped-def]
    env("development")
    assert allowed("http://localhost:8082") == "http://localhost:8082"
    assert allowed("http://127.0.0.1:19006") == "http://127.0.0.1:19006"
    assert allowed("http://evil.example.com") is None
    assert allowed("http://localhost.evil.com") is None


def test_production_allows_only_configured_origins(env) -> None:  # type: ignore[no-untyped-def]
    env("production", '["https://finpilot.example.com"]')
    assert allowed("https://finpilot.example.com") == "https://finpilot.example.com"
    assert allowed("http://localhost:8082") is None

from collections.abc import Callable, Iterator
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.auth import credentials
from app.auth.credentials import hash_password, issue_token, token_subject, verify_password
from app.auth.router import LOCKOUT, MAX_FAILURES, LoginGuard, TooManyAttempts
from app.core.config import get_settings
from app.main import create_app
from app.market.router import get_clock
from tests.conftest import NOW

PASSWORD = "correct horse battery"
SECRET = "test-secret"
LOGIN = "/api/v1/auth/login"


@pytest.fixture(autouse=True)
def cheap_hashing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(credentials, "N", 2**10)  # keep the tests fast; the format records N


@pytest.fixture
def account(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("AUTH_USERNAME", "hang")
    monkeypatch.setenv("AUTH_PASSWORD_HASH", hash_password(PASSWORD))
    monkeypatch.setenv("AUTH_SECRET", SECRET)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def clock() -> list[datetime]:
    return [NOW]


@pytest.fixture
def app_client(clock: list[datetime]) -> Iterator[TestClient]:
    app = create_app()
    now: Callable[[], datetime] = lambda: clock[0]  # noqa: E731
    app.dependency_overrides[get_clock] = lambda: now
    with TestClient(app) as c:
        yield c


def sign_in(client: TestClient, password: str = PASSWORD, username: str = "hang") -> str:
    response = client.post(LOGIN, json={"username": username, "password": password})
    assert response.status_code == 200, response.json()
    token: str = response.json()["token"]
    return token


# Credentials


def test_passwords_are_salted_and_verified() -> None:
    stored = hash_password(PASSWORD)

    assert stored.startswith("scrypt:1024:8:1:")
    assert "$" not in stored  # Docker Compose would treat it as a variable
    assert stored != hash_password(PASSWORD)
    assert verify_password(PASSWORD, stored)
    assert not verify_password("wrong", stored)
    assert not verify_password(PASSWORD, "garbage")


def test_tokens_expire_and_cannot_be_forged() -> None:
    token = issue_token("hang", NOW + timedelta(days=30), SECRET)

    assert token_subject(token, NOW, SECRET) == "hang"
    assert token_subject(token, NOW + timedelta(days=30), SECRET) is None  # expired
    assert token_subject(token, NOW, "other-secret") is None
    version, _, signature = token.split(".")
    forged = issue_token("admin", NOW + timedelta(days=30), "guess").split(".")[1]
    assert token_subject(f"{version}.{forged}.{signature}", NOW, SECRET) is None
    assert token_subject("not-a-token", NOW, SECRET) is None


def test_login_guard_locks_after_repeated_failures() -> None:
    now = [0.0]
    guard = LoginGuard(clock=lambda: now[0])
    for _ in range(MAX_FAILURES):
        guard.check()
        guard.failed()

    with pytest.raises(TooManyAttempts):
        guard.check()
    now[0] = LOCKOUT
    guard.check()  # the failures have aged out


# API


@pytest.mark.usefixtures("account")
def test_every_route_but_health_and_login_needs_a_token(app_client: TestClient) -> None:
    assert app_client.get("/api/v1/health").status_code == 200
    for method, path in [
        ("GET", "/api/v1/watchlist"),
        ("GET", "/api/v1/market/search?q=nv"),
        ("GET", "/api/v1/forecast/NVDA"),
        ("POST", "/api/v1/forecast/NVDA/backtest"),
        ("GET", "/api/v1/strategies/NVDA"),
        ("GET", "/api/v1/valuation/NVDA"),
        ("GET", "/api/v1/fundamentals/NVDA"),
        ("GET", "/api/v1/portfolio"),
        ("POST", "/api/v1/portfolio/transactions"),
        ("POST", "/api/v1/portfolio/scenario"),
        ("POST", "/api/v1/agent/chat"),
        ("GET", "/api/v1/agent/conversations"),
        ("POST", "/api/v1/agent/conversations/1/retry"),
        ("GET", "/api/v1/agent/usage"),
        ("GET", "/api/v1/alerts"),
        ("POST", "/api/v1/alerts"),
        ("GET", "/api/v1/reports/latest"),
        ("GET", "/api/v1/notifications"),
        ("PUT", "/api/v1/notifications/settings"),
        ("POST", "/api/v1/notifications/devices"),
        ("GET", "/api/v1/auth/me"),
    ]:
        response = app_client.request(method, path)
        assert (response.status_code, response.json()) == (401, {"error": "unauthorized"}), path

    bad = {"Authorization": "Bearer v1.e30.nope"}
    assert app_client.get("/api/v1/watchlist", headers=bad).status_code == 401


@pytest.mark.usefixtures("account")
def test_sign_in_and_use_the_token(app_client: TestClient, clock: list[datetime]) -> None:
    response = app_client.post(LOGIN, json={"username": "hang", "password": PASSWORD})
    body = response.json()

    assert set(body) == {"username", "token", "expires_at"}
    assert body["expires_at"].startswith((NOW + timedelta(days=30)).isoformat()[:19])
    headers = {"Authorization": f"Bearer {body['token']}"}
    assert app_client.get("/api/v1/auth/me", headers=headers).json() == {"username": "hang"}

    clock[0] = NOW + timedelta(days=31)
    assert app_client.get("/api/v1/auth/me", headers=headers).status_code == 401


@pytest.mark.usefixtures("account")
def test_wrong_credentials_and_lockout(app_client: TestClient) -> None:
    for username, password in [("hang", "wrong"), ("someone", PASSWORD), ("háng", PASSWORD)]:
        response = app_client.post(LOGIN, json={"username": username, "password": password})
        assert (response.status_code, response.json()) == (401, {"error": "invalid_credentials"})
    for _ in range(MAX_FAILURES - 3):
        app_client.post(LOGIN, json={"username": "hang", "password": "wrong"})

    locked = app_client.post(LOGIN, json={"username": "hang", "password": PASSWORD})

    assert (locked.status_code, locked.json()) == (429, {"error": "too_many_attempts"})


@pytest.mark.usefixtures("account")
def test_changing_the_secret_signs_every_device_out(
    app_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = {"Authorization": f"Bearer {sign_in(app_client)}"}

    monkeypatch.setenv("AUTH_SECRET", "rotated")
    get_settings.cache_clear()

    assert app_client.get("/api/v1/auth/me", headers=headers).status_code == 401


def test_without_an_account_nothing_but_health_answers(
    app_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("AUTH_USERNAME", "AUTH_PASSWORD_HASH", "AUTH_SECRET"):
        monkeypatch.setenv(name, "")
    get_settings.cache_clear()

    login = app_client.post(LOGIN, json={"username": "hang", "password": PASSWORD})

    assert (login.status_code, login.json()) == (503, {"error": "auth_not_configured"})
    assert app_client.get("/api/v1/watchlist").status_code == 503
    assert app_client.get("/api/v1/health").status_code == 200
    get_settings.cache_clear()

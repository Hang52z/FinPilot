"""Accounts and sessions end to end: no dependency overrides for signing in."""

import logging
import re
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import credentials
from app.auth.credentials import (
    Claims,
    hash_password,
    issue_access_token,
    read_access_token,
    verify_password,
)
from app.auth.models import AuditEvent, AuthSession
from app.auth.service import AuthService
from app.core.clock import get_clock
from app.core.config import get_settings
from app.core.ratelimit import SlidingWindow
from app.main import create_app
from tests.conftest import NOW

PASSWORD = "correct horse battery"
SECRET = "test-secret"
AUTH = "/api/v1/auth"
PUBLIC = {
    "/api/v1/health",
    f"{AUTH}/login",
    f"{AUTH}/register",
    f"{AUTH}/refresh",
    f"{AUTH}/registration",
}


@pytest.fixture(autouse=True)
def cheap_hashing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(credentials, "N", 2**10)  # keep the tests fast; the format records N


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[..., None]]:
    def set_env(**values: str) -> None:
        for name, value in values.items():
            monkeypatch.setenv(name.upper(), value)
        get_settings.cache_clear()

    set_env(auth_secret=SECRET, registration_open="false")
    yield set_env
    get_settings.cache_clear()


@pytest.fixture
def client(db: Session, env: Callable[..., None], clock: list[datetime]) -> Iterator[TestClient]:
    app = create_app()
    now: Callable[[], datetime] = lambda: clock[0]  # noqa: E731
    app.dependency_overrides[get_clock] = lambda: now
    # https: the refresh cookie is Secure, so the client only sends it over https.
    with TestClient(app, base_url="https://testserver") as c:
        yield c


@pytest.fixture
def hang(db: Session) -> int:
    return AuthService(db, lambda: NOW, SECRET).create_user("hang", PASSWORD).id


def login(client: TestClient, password: str = PASSWORD, **body: str) -> dict[str, str]:
    response = client.post(f"{AUTH}/login", json={"username": "hang", "password": password} | body)
    assert response.status_code == 200, response.json()
    data: dict[str, str] = response.json()
    return data


def bearer(session: dict[str, str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {session['access_token']}"}


def refresh(client: TestClient, token: str) -> int:
    status: int = client.post(f"{AUTH}/refresh", json={"refresh_token": token}).status_code
    return status


def events(db: Session) -> list[str]:
    db.expire_all()
    return list(db.scalars(select(AuditEvent.event).order_by(AuditEvent.id)))


# Credentials ----------------------------------------------------------------------------------


def test_passwords_are_salted_and_verified() -> None:
    stored = hash_password(PASSWORD)

    assert stored.startswith("scrypt:1024:8:1:")
    assert stored != hash_password(PASSWORD)
    assert verify_password(PASSWORD, stored)
    assert not verify_password("wrong", stored)
    assert not verify_password(PASSWORD, "garbage")


def test_access_tokens_expire_and_cannot_be_forged() -> None:
    token = issue_access_token(Claims(1, 7), NOW + timedelta(minutes=15), SECRET)

    assert read_access_token(token, NOW, SECRET) == Claims(1, 7)
    assert read_access_token(token, NOW + timedelta(minutes=15), SECRET) is None  # expired
    assert read_access_token(token, NOW, "other-secret") is None
    version, _, signature = token.split(".")
    other = issue_access_token(Claims(2, 7), NOW + timedelta(minutes=15), "guess")
    assert read_access_token(f"{version}.{other.split('.')[1]}.{signature}", NOW, SECRET) is None
    assert read_access_token("v1.e30.nope", NOW, SECRET) is None  # the old single-account format


def test_sliding_window() -> None:
    now = [0.0]
    window = SlidingWindow(2, 60, clock=lambda: now[0])

    assert window.hit("a") and window.hit("a") and not window.hit("a")
    assert window.hit("b")  # keys are independent
    now[0] = 60
    assert window.hit("a")  # the old events aged out


# Protection -----------------------------------------------------------------------------------


def test_every_route_but_the_public_ones_needs_a_token(client: TestClient) -> None:
    paths = client.app.openapi()["paths"]  # type: ignore[attr-defined]
    protected = [
        (method.upper(), path)
        for path, operations in paths.items()
        if path not in PUBLIC
        for method in operations
    ]
    assert len(protected) > 40  # every module's routes are in the list
    for method, route in protected:
        path = re.sub(r"\{[^}]+\}", "1", route)
        response = client.request(method, path)
        assert (response.status_code, response.json()) == (401, {"error": "unauthorized"}), (
            method,
            route,
        )
        forged = client.request(method, path, headers={"Authorization": "Bearer v2.e30.x"})
        assert forged.status_code == 401, (method, route)
    assert client.get("/api/v1/health").status_code == 200


def test_without_a_secret_nothing_but_health_answers(
    client: TestClient, env: Callable[..., None]
) -> None:
    env(auth_secret="")

    response = client.post(f"{AUTH}/login", json={"username": "hang", "password": PASSWORD})

    assert (response.status_code, response.json()) == (503, {"error": "auth_not_configured"})
    assert client.get("/api/v1/watchlist").status_code == 503
    assert client.get("/api/v1/health").status_code == 200


# Signing in and sessions ----------------------------------------------------------------------


@pytest.mark.usefixtures("hang")
def test_sign_in_refresh_and_expiry(client: TestClient, clock: list[datetime]) -> None:
    response = client.post(f"{AUTH}/login", json={"username": "HANG", "password": PASSWORD})
    session = response.json()

    assert "set-cookie" not in response.headers  # the phone app gets its token in the body
    assert set(session) == {"username", "access_token", "expires_at", "refresh_token"}
    assert session["username"] == "hang" and session["refresh_token"]  # usernames ignore case
    assert client.get(f"{AUTH}/me", headers=bearer(session)).json() == {"username": "hang"}

    clock[0] = NOW + timedelta(minutes=16)  # the access token has expired
    assert client.get(f"{AUTH}/me", headers=bearer(session)).status_code == 401
    renewed = client.post(f"{AUTH}/refresh", json={"refresh_token": session["refresh_token"]})
    assert renewed.status_code == 200
    fresh = renewed.json()
    assert fresh["refresh_token"] not in (None, session["refresh_token"])  # rotated
    assert client.get(f"{AUTH}/me", headers=bearer(fresh)).status_code == 200

    clock[0] += timedelta(days=31)  # unused for longer than a session lasts
    expired = client.post(f"{AUTH}/refresh", json={"refresh_token": fresh["refresh_token"]})
    assert (expired.status_code, expired.json()) == (401, {"error": "unauthorized"})


@pytest.mark.usefixtures("hang")
def test_a_reused_refresh_token_ends_the_session(
    client: TestClient, db: Session, clock: list[datetime]
) -> None:
    session = login(client)
    first = client.post(f"{AUTH}/refresh", json={"refresh_token": session["refresh_token"]}).json()

    # Within a minute (two requests racing), the old token gives an access token only.
    raced = client.post(f"{AUTH}/refresh", json={"refresh_token": session["refresh_token"]})
    assert raced.status_code == 200 and raced.json()["refresh_token"] is None

    # Later, the old token means a copy exists: the whole session ends.
    clock[0] = NOW + timedelta(minutes=5)
    assert refresh(client, session["refresh_token"]) == 401
    assert client.get(f"{AUTH}/me", headers=bearer(first)).status_code == 401
    assert refresh(client, first["refresh_token"]) == 401
    assert events(db)[-1] == "refresh_reused"


@pytest.mark.usefixtures("hang")
def test_the_web_app_keeps_its_refresh_token_in_a_cookie(client: TestClient) -> None:
    response = client.post(
        f"{AUTH}/login", json={"username": "hang", "password": PASSWORD, "client": "web"}
    )
    session = response.json()
    cookie = response.headers["set-cookie"].lower()

    assert session["refresh_token"] is None  # never readable by scripts
    for part in ("finpilot_refresh=", "httponly", "secure", "samesite=strict", "path=/api/v1/auth"):
        assert part in cookie, part
    renewed = client.post(f"{AUTH}/refresh", json={})
    assert renewed.status_code == 200 and renewed.json()["refresh_token"] is None
    assert "finpilot_refresh=" in renewed.headers["set-cookie"]  # rotated

    signed_out = client.post(f"{AUTH}/logout", headers=bearer(renewed.json()))
    assert signed_out.status_code == 204
    assert client.get(f"{AUTH}/me", headers=bearer(renewed.json())).status_code == 401
    assert client.post(f"{AUTH}/refresh", json={}).status_code == 401


@pytest.mark.usefixtures("hang")
def test_wrong_credentials_and_lockout_per_username(client: TestClient, db: Session) -> None:
    for username, password in [("hang", "wrong"), ("someone", PASSWORD), ("háng", PASSWORD)]:
        response = client.post(f"{AUTH}/login", json={"username": username, "password": password})
        assert (response.status_code, response.json()) == (401, {"error": "invalid_credentials"})
    for _ in range(4):
        client.post(f"{AUTH}/login", json={"username": "hang", "password": "wrong"})

    locked = client.post(f"{AUTH}/login", json={"username": "hang", "password": PASSWORD})

    assert (locked.status_code, locked.json()) == (429, {"error": "too_many_attempts"})
    other = client.post(f"{AUTH}/login", json={"username": "someone", "password": "x"})
    assert other.status_code == 401  # other usernames are not locked
    assert events(db).count("sign_in_failed") == 8


@pytest.mark.usefixtures("hang")
def test_changing_the_password_signs_other_devices_out(client: TestClient, db: Session) -> None:
    phone, laptop = login(client), login(client)
    url, headers = f"{AUTH}/password", bearer(laptop)

    wrong = client.post(
        url, headers=headers, json={"current_password": "x", "new_password": "y" * 12}
    )
    weak = client.post(
        url, headers=headers, json={"current_password": PASSWORD, "new_password": "short"}
    )
    assert (wrong.status_code, wrong.json()) == (401, {"error": "invalid_credentials"})
    assert (weak.status_code, weak.json()) == (422, {"error": "invalid_password"})

    new = "a much better passphrase"
    changed = client.post(
        url, headers=headers, json={"current_password": PASSWORD, "new_password": new}
    )

    assert changed.status_code == 204
    assert client.get(f"{AUTH}/me", headers=bearer(laptop)).status_code == 200
    assert client.get(f"{AUTH}/me", headers=bearer(phone)).status_code == 401
    assert refresh(client, phone["refresh_token"]) == 401
    assert login(client, password=new)
    assert "password_changed" in events(db)


@pytest.mark.usefixtures("hang")
def test_changing_the_secret_signs_every_device_out(
    client: TestClient, env: Callable[..., None]
) -> None:
    session = login(client)

    env(auth_secret="rotated")

    assert client.get(f"{AUTH}/me", headers=bearer(session)).status_code == 401


# Registration ---------------------------------------------------------------------------------


def test_registration_is_closed_by_default(client: TestClient) -> None:
    assert client.get(f"{AUTH}/registration").json() == {"open": False}
    closed = client.post(
        f"{AUTH}/register", json={"username": "newbie", "password": "long enough pass"}
    )
    assert (closed.status_code, closed.json()) == (403, {"error": "registration_closed"})


@pytest.mark.usefixtures("hang")
def test_open_registration(client: TestClient, env: Callable[..., None]) -> None:
    env(registration_open="true")
    url = f"{AUTH}/register"

    created = client.post(url, json={"username": "newbie", "password": "long enough pass"})
    assert created.status_code == 201
    me = client.get(f"{AUTH}/me", headers=bearer(created.json()))
    assert me.json() == {"username": "newbie"}
    for body, code in [
        ({"username": "HANG", "password": "long enough pass"}, "username_taken"),
        ({"username": "a b", "password": "long enough pass"}, "invalid_username"),
        ({"username": "x", "password": "long enough pass"}, "invalid_username"),
        ({"username": "another", "password": "too short"}, "invalid_password"),
        ({"username": "samesame12", "password": "SameSame12"}, "invalid_password"),
    ]:
        assert client.post(url, json=body).json() == {"error": code}, body
    assert client.get(f"{AUTH}/registration").json() == {"open": True}


def test_sign_ups_are_limited(client: TestClient, env: Callable[..., None]) -> None:
    env(registration_open="true")
    codes = [
        client.post(
            f"{AUTH}/register", json={"username": f"user{i}", "password": "long enough pass"}
        ).status_code
        for i in range(11)
    ]
    assert codes == [201] * 10 + [429]


# Limits and logs ------------------------------------------------------------------------------


@pytest.mark.usefixtures("hang")
def test_requests_per_user_are_limited(
    db: Session, env: Callable[..., None], clock: list[datetime]
) -> None:
    env(rate_limit_per_minute="3")
    app = create_app()
    now: Callable[[], datetime] = lambda: clock[0]  # noqa: E731
    app.dependency_overrides[get_clock] = lambda: now
    with TestClient(app, base_url="https://testserver") as client:
        headers = bearer(login(client))
        codes = [client.get("/api/v1/alerts", headers=headers).status_code for _ in range(4)]
        last = client.get("/api/v1/alerts", headers=headers).json()
    assert codes == [200, 200, 200, 429]
    assert last == {"error": "rate_limited"}


@pytest.mark.usefixtures("hang")
def test_secrets_never_reach_the_logs(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)

    session = login(client)
    renewed = client.post(f"{AUTH}/refresh", json={"refresh_token": session["refresh_token"]})
    client.post(f"{AUTH}/login", json={"username": "hang", "password": "a wrong password"})

    secrets = [PASSWORD, "a wrong password", session["access_token"], session["refresh_token"]]
    secrets += [renewed.json()["refresh_token"], renewed.json()["access_token"], SECRET]
    assert caplog.records  # the requests were logged
    for secret in secrets:
        assert secret not in caplog.text


@pytest.mark.usefixtures("hang")
def test_security_events_are_audited(client: TestClient, db: Session) -> None:
    session = login(client)
    client.post(f"{AUTH}/login", json={"username": "hang", "password": "wrong"})
    client.post(f"{AUTH}/logout", headers=bearer(session))

    assert events(db) == ["registered", "signed_in", "sign_in_failed", "signed_out"]
    assert db.scalars(select(AuthSession.revoked_at)).one() is not None

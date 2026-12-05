"""Export everything an account owns; delete the account with all of it."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.alerts.models import Alert
from app.auth.models import AuditEvent, AuthSession, User
from app.market.models import Security, WatchlistItem
from app.portfolio.models import Portfolio, Transaction
from tests.conftest import FakeProvider
from tests.test_auth import (  # noqa: F401  (fixtures)
    PASSWORD,
    bearer,
    cheap_hashing,
    client,
    env,
    hang,
    login,
)
from tests.test_portfolio_api import stocks

# Signed in for real (test_auth's client), so deletion ends a real session.
pytestmark = pytest.mark.usefixtures("hang", "cheap_hashing")


@pytest.fixture
def owner(client: TestClient, provider: FakeProvider) -> Iterator[dict[str, str]]:  # noqa: F811
    from app.market.router import get_provider

    stocks(provider)
    client.app.dependency_overrides[get_provider] = lambda: provider  # type: ignore[attr-defined]
    headers = bearer(login(client))
    assert client.post("/api/v1/watchlist", json={"symbol": "NVDA"}, headers=headers).is_success
    trade = {
        "request_id": "export-1",
        "kind": "buy",
        "trade_date": "2026-01-05",
        "symbol": "NVDA",
        "quantity": "10",
        "price": "100.25",
        "fx_rate": "1.5",
    }
    assert client.post("/api/v1/portfolio/transactions", json=trade, headers=headers).is_success
    alert = {"kind": "price_below", "symbol": "NVDA", "threshold": "90"}
    assert client.post("/api/v1/alerts", json=alert, headers=headers).is_success
    yield headers


def count(db: Session, model: type, *where: object) -> int:
    db.expire_all()
    return db.scalar(select(func.count()).select_from(model).where(*where)) or 0  # type: ignore[arg-type]


def test_export_has_everything_the_account_owns(
    client: TestClient,  # noqa: F811
    owner: dict[str, str],
    db: Session,
) -> None:
    response = client.get("/api/v1/account/export", headers=owner)

    assert response.status_code == 200
    assert response.headers["content-disposition"].startswith('attachment; filename="finpilot-')
    data = response.json()
    assert data["account"]["username"] == "hang"
    assert [w["symbol"] for w in data["watchlist"]] == ["NVDA"]
    [trade] = data["portfolio"]["transactions"]
    assert (trade["symbol"], trade["quantity"], trade["price"]) == (
        "NVDA",
        "10.00000000",
        "100.2500000000",
    )
    assert data["alerts"][0]["kind"] == "price_below"
    assert data["conversations"] == [] and data["reports"] == []
    text = response.text
    assert "password" not in text and "user_id" not in text  # no credentials or internal links
    assert db.scalars(select(AuditEvent.event)).all()[-1] == "data_exported"


def test_deleting_the_account_removes_all_its_data(
    client: TestClient,  # noqa: F811
    owner: dict[str, str],
    db: Session,
) -> None:
    url = "/api/v1/account"
    wrong = client.request("DELETE", url, headers=owner, json={"password": "not it"})
    assert (wrong.status_code, wrong.json()) == (401, {"error": "invalid_credentials"})
    assert count(db, User) == 1

    deleted = client.request("DELETE", url, headers=owner, json={"password": PASSWORD})

    assert deleted.status_code == 204
    for model in (User, AuthSession, WatchlistItem, Portfolio, Transaction, Alert):
        assert count(db, model) == 0, model
    assert count(db, Security) == 1  # shared market data stays
    assert client.get("/api/v1/auth/me", headers=owner).status_code == 401
    failed = client.post("/api/v1/auth/login", json={"username": "hang", "password": PASSWORD})
    assert failed.status_code == 401
    # The audit log keeps the event, with the old id but no name.
    events = db.scalars(select(AuditEvent.event)).all()
    assert events[-2:] == ["account_deleted", "sign_in_failed"]

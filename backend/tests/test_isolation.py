"""No user can see or change another user's data, by listing it or by guessing its id."""

from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.agent.models import ChatMessage, Conversation
from app.auth.service import CurrentUser
from app.notifications.service import NotificationService
from app.reports.models import Report
from tests.conftest import NOW, FakeProvider, add_user
from tests.test_notifications_api import FakePush
from tests.test_portfolio_api import buy, stocks


def test_each_user_sees_only_their_own_data(
    api: TestClient,
    db: Session,
    provider: FakeProvider,
    signed_in: list[CurrentUser],
    user: CurrentUser,
) -> None:
    stocks(provider)
    # The first user's data.
    assert api.post("/api/v1/watchlist", json={"symbol": "NVDA"}).status_code == 201
    trade = buy(api, "NVDA", "10", "100", request_id="shared-request-id").json()
    alert = api.post(
        "/api/v1/alerts", json={"kind": "price_above", "symbol": "NVDA", "threshold": "160"}
    ).json()
    settings = api.get("/api/v1/notifications/settings").json()
    api.put("/api/v1/notifications/settings", json=settings | {"daily_time": "07:00"})
    NotificationService(db, lambda: NOW, None, user.id).notify(
        "report", "report:2026-11-25", {"type": "report", "date": "2026-11-25"}, "/report/x"
    )
    conversation = Conversation(user_id=user.id, title="NVDA?", created_at=NOW, updated_at=NOW)
    db.add(conversation)
    db.flush()
    db.add(
        ChatMessage(
            conversation_id=conversation.id,
            role="user",
            content="NVDA?",
            tools=[],
            unsupported=[],
            created_at=NOW,
        )
    )
    day = date(2026, 11, 25)
    db.add(
        Report(
            user_id=user.id,
            market_date=day,
            status="complete",
            attempts=1,
            data={"stocks": []},
            summary_unsupported=[],
            started_at=NOW,
            finished_at=NOW,
        )
    )
    db.commit()

    signed_in[0] = add_user(db, "other")

    assert api.get("/api/v1/watchlist").json()["items"] == []
    assert api.delete("/api/v1/watchlist/NVDA").status_code == 404
    portfolio = api.get("/api/v1/portfolio").json()
    assert (portfolio["transactions"], portfolio["holdings"]) == (0, [])
    assert api.get("/api/v1/portfolio/transactions").json()["transactions"] == []
    tx = f"/api/v1/portfolio/transactions/{trade['id']}"
    assert api.delete(tx).status_code == 404
    assert (
        api.put(tx, json={"kind": "deposit", "trade_date": "2026-01-02", "amount": "1"}).status_code
        == 404
    )
    # A request id another user used is just a new request here, not their transaction.
    again = buy(api, "NVDA", "1", "100", request_id="shared-request-id")
    assert again.status_code == 201 and again.json()["id"] != trade["id"]

    assert api.get("/api/v1/alerts").json()["alerts"] == []
    assert api.patch(f"/api/v1/alerts/{alert['id']}", json={"enabled": False}).status_code == 404
    assert api.delete(f"/api/v1/alerts/{alert['id']}").status_code == 404

    assert api.get("/api/v1/notifications").json() == {"notifications": [], "unread": 0}
    assert api.get("/api/v1/notifications/settings").json()["daily_time"] == "10:30:00"

    assert api.get("/api/v1/agent/conversations").json()["conversations"] == []
    for method in ("GET", "DELETE"):
        response = api.request(method, f"/api/v1/agent/conversations/{conversation.id}")
        assert response.json() == {"error": "conversation_not_found"}, method
    assert api.get("/api/v1/agent/usage").json()["total"]["answers"] == 0

    assert api.get("/api/v1/reports").json()["reports"] == []
    assert api.get(f"/api/v1/reports/{day}").status_code == 404
    assert api.get("/api/v1/reports/latest").status_code == 404

    # The first user's data is untouched.
    signed_in[0] = user
    assert [i["symbol"] for i in api.get("/api/v1/watchlist").json()["items"]] == ["NVDA"]
    assert api.get("/api/v1/portfolio").json()["transactions"] == 1
    assert api.get("/api/v1/alerts").json()["alerts"][0]["enabled"] is True
    assert api.get("/api/v1/notifications").json()["unread"] == 1
    assert api.get(f"/api/v1/agent/conversations/{conversation.id}").status_code == 200
    assert api.get("/api/v1/reports/latest").json()["market_date"] == "2026-11-25"


def test_a_push_device_belongs_to_the_last_user_signed_in_on_it(
    api: TestClient, db: Session, signed_in: list[CurrentUser], user: CurrentUser
) -> None:
    device = {"token": "ExponentPushToken[shared-phone]", "platform": "ios"}
    assert api.post("/api/v1/notifications/devices", json=device).status_code == 201

    signed_in[0] = other = add_user(db, "other")
    assert api.post("/api/v1/notifications/devices", json=device).status_code == 200

    push = FakePush()
    payload = {"type": "report", "date": "2026-11-25", "count": 1}
    NotificationService(db, lambda: NOW, push, user.id).notify("report", "a", payload, "/")
    assert push.sent == []  # the phone is now the other user's
    NotificationService(db, lambda: NOW, push, other.id).notify("report", "a", payload, "/")
    assert [m.token for m in push.sent] == [device["token"]]

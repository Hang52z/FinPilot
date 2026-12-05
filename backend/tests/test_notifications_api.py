import json
from collections.abc import Sequence
from datetime import datetime

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.service import CurrentUser
from app.notifications.models import Notification, PushDevice
from app.notifications.push import ExpoPush, PushMessage, PushResult, message_text
from app.notifications.router import get_push
from app.notifications.service import NotificationService
from tests.conftest import NOW

URL = "/api/v1/notifications"
TOKEN = "ExponentPushToken[abcdefghijklmnop]"


class FakePush:
    def __init__(self, error: str | None = None) -> None:
        self.sent: list[PushMessage] = []
        self.error = error

    def send(self, messages: Sequence[PushMessage]) -> list[PushResult]:
        self.sent += messages
        return [PushResult(m.token, self.error is None, self.error) for m in messages]


@pytest.fixture
def push(api: TestClient) -> FakePush:
    fake = FakePush()
    api.app.dependency_overrides[get_push] = lambda: fake  # type: ignore[attr-defined]
    return fake


def now() -> datetime:
    return NOW


def alert(symbol: str = "NVDA") -> dict[str, object]:
    return {
        "type": "alert",
        "alert": "price_above",
        "symbol": symbol,
        "value": "151.20",
        "threshold": "150",
        "date": "2026-11-25",
    }


def test_settings_default_to_melbourne(api: TestClient) -> None:
    assert api.get(f"{URL}/settings").json() == {
        "timezone": "Australia/Melbourne",
        "daily_time": "10:30:00",
        "language": "en",
        "report": True,
        "price": True,
        "risk": True,
        "earnings": True,
    }
    body = {**api.get(f"{URL}/settings").json(), "daily_time": "07:45", "price": False}
    assert api.put(f"{URL}/settings", json=body).json()["daily_time"] == "07:45:00"
    assert api.get(f"{URL}/settings").json()["price"] is False

    bad = api.put(f"{URL}/settings", json={**body, "timezone": "Mars/Olympus"})
    assert (bad.status_code, bad.json()["fields"]) == (422, ["body.timezone"])


def test_a_notification_is_created_and_pushed_once(
    api: TestClient, db: Session, push: FakePush, user: CurrentUser
) -> None:
    assert api.post(f"{URL}/devices", json={"token": TOKEN, "platform": "ios"}).status_code == 201
    assert api.post(f"{URL}/devices", json={"token": TOKEN, "platform": "ios"}).status_code == 200
    service = NotificationService(db, now, push, user.id)

    first = service.notify("price", "alert:1:2026-11-25", alert(), "/stock/NVDA")
    again = service.notify("price", "alert:1:2026-11-25", alert(), "/stock/NVDA")

    assert first is not None and again is None
    assert [(m.title, m.body, m.url) for m in push.sent] == [
        ("NVDA closed above 150", "Close 151.20 on 2026-11-25", "/stock/NVDA")
    ]
    assert db.scalars(select(Notification.push_status)).all() == ["sent"]

    inbox = api.get(URL).json()
    assert inbox["unread"] == 1
    assert inbox["notifications"][0] | {"created_at": None} == {
        "id": first,
        "category": "price",
        "payload": alert(),
        "url": "/stock/NVDA",
        "created_at": None,
        "read": False,
    }
    assert api.post(f"{URL}/read").status_code == 204
    assert api.get(URL).json()["unread"] == 0


def test_switched_off_categories_create_nothing(
    api: TestClient, db: Session, user: CurrentUser
) -> None:
    body = {**api.get(f"{URL}/settings").json(), "risk": False}
    api.put(f"{URL}/settings", json=body)
    service = NotificationService(db, now, None, user.id)
    assert service.notify("risk", "alert:2:2026-11-25", alert(), "/stock/NVDA") is None
    assert service.notify("price", "alert:3:2026-11-25", alert(), "/stock/NVDA") is not None
    assert len(api.get(URL).json()["notifications"]) == 1


def test_without_a_device_nothing_is_pushed(db: Session, user: CurrentUser) -> None:
    push = FakePush()
    NotificationService(db, now, push, user.id).notify("price", "k1", alert(), "/stock/NVDA")
    assert push.sent == []
    assert db.scalars(select(Notification.push_status)).all() == ["no_device"]


def test_a_device_that_is_gone_is_forgotten(
    api: TestClient, db: Session, user: CurrentUser
) -> None:
    api.post(f"{URL}/devices", json={"token": TOKEN, "platform": "android"})
    NotificationService(db, now, FakePush("DeviceNotRegistered"), user.id).notify(
        "price", "k2", alert(), "/stock/NVDA"
    )
    row = db.scalars(select(Notification)).one()
    assert (row.push_status, row.push_error) == ("failed", "DeviceNotRegistered")
    assert db.scalars(select(PushDevice)).all() == []

    assert api.post(f"{URL}/devices", json={"token": "abc", "platform": "ios"}).status_code == 422
    api.post(f"{URL}/devices", json={"token": TOKEN, "platform": "ios"})
    assert api.delete(f"{URL}/devices/{TOKEN}").status_code == 204
    assert db.scalars(select(PushDevice)).all() == []


def test_message_text_in_both_languages() -> None:
    report = {"type": "report", "date": "2026-11-25", "count": 3}
    assert message_text(report, "en") == (
        "Daily report · 2026-11-25",
        "Closes, forecasts and filings for 3 stocks",
    )
    assert message_text(alert(), "zh") == ("NVDA 收盘高于 150", "2026-11-25 收盘价 151.20")
    earnings = {"type": "earnings", "alert": "earnings", "symbol": "NVDA", "form": "10-Q"}
    assert message_text(earnings, "en")[0] == "NVDA filed a 10-Q"


def test_expo_push_reads_its_tickets() -> None:
    sent: list[object] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        assert request.headers["authorization"] == "Bearer secret"
        tickets = [
            {"status": "ok", "id": "1"},
            {"status": "error", "details": {"error": "DeviceNotRegistered"}},
        ]
        return httpx.Response(200, json={"data": tickets})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    push = ExpoPush(client, "https://exp.host/--/api/v2/push/send", "secret")
    messages = [PushMessage("a", "T", "B", "/report/2026-11-25"), PushMessage("b", "T", "B", "/")]

    assert push.send(messages) == [
        PushResult("a", True),
        PushResult("b", False, "DeviceNotRegistered"),
    ]
    assert sent == [
        [
            {"to": "a", "title": "T", "body": "B", "data": {"url": "/report/2026-11-25"}},
            {"to": "b", "title": "T", "body": "B", "data": {"url": "/"}},
        ]
    ]

    down = ExpoPush(
        httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(503))),
        "https://x",
        None,
    )
    assert down.send(messages[:1]) == [PushResult("a", False, "HTTPStatusError")]

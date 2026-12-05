"""The daily job: report, alerts and delivery, through `worker.run_once` with fake providers."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.llm import LLMUnavailable
from app.notifications.models import Notification
from app.reports.models import Report
from app.worker import Deps, run_once
from tests.conftest import FakeFilingsProvider, FakeProvider
from tests.test_agent_api import FakeLLM, say
from tests.test_forecast_api import store_prices

DAY = date(2026, 11, 25)  # the session ready at the test clock (NOW)


@pytest.fixture
def run(
    db: Session, provider: FakeProvider, sec: FakeFilingsProvider, clock: list[datetime]
) -> Any:
    def run_with(llm: FakeLLM | None = None) -> None:
        run_once(db, Deps(provider, sec, None, llm), lambda: clock[0])

    return run_with


@pytest.fixture
def watched(api: TestClient, provider: FakeProvider) -> TestClient:
    store_prices(api, provider)
    assert api.post("/api/v1/watchlist", json={"symbol": "NVDA"}).is_success
    return api


def notifications(db: Session) -> list[Notification]:
    return list(db.scalars(select(Notification).order_by(Notification.id)))


def settings(api: TestClient, **changes: object) -> None:
    body = api.get("/api/v1/notifications/settings").json()
    assert api.put("/api/v1/notifications/settings", json=body | changes).is_success


def test_report_is_built_once_and_delivered_at_the_users_time(
    watched: TestClient, db: Session, run: Any, clock: list[datetime]
) -> None:
    # 12:00 in Melbourne when the report is built; it arrives at 18:00 there.
    settings(watched, daily_time="18:00")
    run(FakeLLM(say("- NVDA closed at the price shown; forecasts are not validated.")))

    report = watched.get(f"/api/v1/reports/{DAY}").json()
    assert (report["status"], report["error"], report["stocks"]) == ("complete", None, 1)
    stock = report["data"]["stocks"][0]
    assert (stock["symbol"], stock["fresh"], stock["date"]) == ("NVDA", True, "2026-11-25")
    assert stock["forecast"]["horizon"] == 30 and stock["forecast"]["validated"] is False
    assert isinstance(stock["filings"], list)
    assert report["summary"].startswith("- NVDA closed")
    assert (report["model"], report["summary_unsupported"]) == ("fake-model", [])
    assert notifications(db) == []

    clock[0] = datetime(2026, 11, 26, 7, 0, tzinfo=UTC)  # 18:00 in Melbourne
    run(FakeLLM())  # nothing is rebuilt, so the model is not called
    run(FakeLLM())
    [delivered] = notifications(db)
    assert (delivered.category, delivered.url) == ("report", "/report/2026-11-25")
    assert delivered.payload == {"type": "report", "date": "2026-11-25", "count": 1}
    assert db.scalars(select(Report.attempts)).all() == [1]

    assert watched.get("/api/v1/reports/latest").json()["market_date"] == "2026-11-25"
    assert [r["market_date"] for r in watched.get("/api/v1/reports").json()["reports"]] == [
        "2026-11-25"
    ]


def test_a_holiday_makes_no_report(
    watched: TestClient, db: Session, run: Any, clock: list[datetime]
) -> None:
    run()
    clock[0] = datetime(2026, 11, 26, 20, 0, tzinfo=UTC)  # Thanksgiving afternoon in New York
    run()
    assert db.scalars(select(Report.market_date)).all() == [DAY]


def test_old_prices_never_make_a_report(
    api: TestClient, provider: FakeProvider, db: Session, run: Any, clock: list[datetime]
) -> None:
    store_prices(api, provider)
    api.post("/api/v1/watchlist", json={"symbol": "NVDA"})
    clock[0] = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)  # Friday the 27th's data is missing

    run()
    failed = api.get("/api/v1/reports/2026-11-27").json()
    assert (failed["status"], failed["error"]) == ("failed", "data_not_updated")
    assert failed["data"]["stocks"][0]["fresh"] is False
    missing = api.get("/api/v1/reports/latest")
    assert (missing.status_code, missing.json()) == (404, {"error": "report_not_found"})

    run()  # too soon to retry
    clock[0] += timedelta(minutes=31)
    run()
    assert db.scalars(select(Report.attempts)).all() == [2]
    assert notifications(db) == []


def test_alerts_fire_once_with_current_data(
    watched: TestClient, db: Session, run: Any, clock: list[datetime]
) -> None:
    last = watched.get("/api/v1/market/stocks/NVDA").json()["last_close"]
    close, change = float(last["close"]), float(last["change"])
    kind = "price_above" if change > 0 else "price_below"
    threshold = f"{close - change / 2:.2f}"  # between yesterday's and today's close
    watched.post("/api/v1/alerts", json={"kind": kind, "symbol": "NVDA", "threshold": threshold})
    watched.post("/api/v1/alerts", json={"kind": "change_pct", "symbol": "NVDA", "threshold": "90"})

    run()
    clock[0] += timedelta(hours=1)
    run()

    alerts = [n for n in notifications(db) if n.category == "price"]
    assert len(alerts) == 1
    assert alerts[0].payload | {"alert_id": None} == {
        "type": "alert",
        "alert": kind,
        "alert_id": None,
        "symbol": "NVDA",
        "value": last["close"],
        "threshold": format(Decimal(threshold).normalize(), "f"),
        "date": "2026-11-25",
    }
    assert alerts[0].url == "/stock/NVDA"
    report = watched.get(f"/api/v1/reports/{DAY}").json()
    assert report["data"]["alerts"] == [alerts[0].id]
    listed = watched.get("/api/v1/alerts").json()["alerts"]
    assert [a["last_fired_on"] for a in listed] == ["2026-11-25", None]


def test_without_a_model_the_report_has_no_summary(watched: TestClient, run: Any) -> None:
    run(FakeLLM(LLMUnavailable()))
    report = watched.get(f"/api/v1/reports/{DAY}").json()
    assert (report["status"], report["summary"], report["summary_error"]) == (
        "complete",
        None,
        "llm_unavailable",
    )


def test_nothing_to_report_on(api: TestClient, db: Session, run: Any) -> None:
    run()
    assert db.scalars(select(Report)).all() == []

from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, make_transient

from app.forecast import walkforward
from app.forecast.models import Backtest, ForecastEvaluation
from app.market.models import MarketPrice
from tests.conftest import NOW, FakeProvider
from tests.test_forecast_api import store_prices

URL = "/api/v1/forecast/NVDA/backtest"
STRATEGIES = "/api/v1/strategies/NVDA"
D = Decimal


def backtests(db: Session) -> list[Backtest]:
    db.expire_all()
    return list(db.scalars(select(Backtest).order_by(Backtest.id)))


def test_backtest_runs_once_per_data_and_reports_every_model_and_horizon(
    api: TestClient, provider: FakeProvider, db: Session
) -> None:
    store_prices(api, provider, days=480)
    assert api.get(URL).json() | {"live": []} == {
        "symbol": "NVDA",
        "status": "none",
        "run": None,
        "current": False,
        "live": [],
        "source": "tiingo",
    }

    started = api.post(URL)  # the test client runs the background task before returning

    assert started.status_code == 202
    body = api.get(URL).json()
    assert (body["status"], body["current"]) == ("complete", True)
    run = body["run"]
    assert run["data_as_of"] == "2026-11-25"
    assert run["first_origin"] < run["split_on"] <= run["last_origin"]
    assert run["origins"] >= 10
    assert (run["paths"], run["step"], run["version"]) == (2000, 21, "1")
    assert run["started_at"].startswith(NOW.isoformat()[:19])
    assert [h["horizon"] for h in run["horizons"]] == [7, 30, 90, 180]
    seven = run["horizons"][0]
    assert [m["model"] for m in seven["models"]] == ["random_walk", "gbm", "bootstrap", "garch"]
    assert seven["selected"] in {"random_walk", "gbm", "bootstrap", "garch"}
    test = seven["models"][1]["test"]
    assert test["count"] > 0
    assert 0 <= D(test["coverage_50"]) <= D(test["coverage_90"]) <= 100
    assert D(test["crps"]) <= D(test["mae"])  # a distribution scores no worse than its median
    assert seven["models"][0]["test"]["directional_accuracy"] is None

    rows = backtests(db)
    assert [r.status for r in rows] == ["complete"]
    assert rows[0].parameters["numpy"] and rows[0].parameters["scipy"]
    assert rows[0].result is not None and rows[0].result["scores"]["garch"]["7"]

    api.post(URL)
    assert len(backtests(db)) == 1  # same data: not run again


def test_forecast_is_validated_only_by_a_backtest(
    api: TestClient, provider: FakeProvider, db: Session
) -> None:
    store_prices(api, provider, days=480)
    assert api.get("/api/v1/forecast/NVDA", params={"model": "gbm"}).json()["validated"] is False

    api.post(URL)
    run = api.get(URL).json()["run"]
    verdict = next(m for m in run["horizons"][1]["models"] if m["model"] == "gbm")["validated"]

    assert api.get("/api/v1/forecast/NVDA", params={"model": "gbm"}).json()["validated"] is verdict


def test_failed_runs_are_kept_with_the_reason(
    api: TestClient, provider: FakeProvider, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    store_prices(api, provider, days=480)

    def broken(*args: object) -> None:
        raise FloatingPointError()

    monkeypatch.setattr(walkforward, "walk_forward", broken)
    api.post(URL)

    assert api.get(URL).json()["status"] == "failed"
    [row] = backtests(db)
    assert (row.status, row.error, row.result) == ("failed", "FloatingPointError", None)

    monkeypatch.undo()
    api.post(URL)  # a failed run may be retried
    assert [r.status for r in backtests(db)] == ["failed", "complete"]


def test_an_interrupted_run_is_reported_as_failed(
    api: TestClient, provider: FakeProvider, db: Session, clock: list[datetime]
) -> None:
    store_prices(api, provider, days=480)
    api.post(URL)
    row = backtests(db)[0]
    row.status, row.result, row.finished_at = "running", None, None
    db.commit()

    assert api.get(URL).json()["status"] == "running"
    clock[0] = NOW + timedelta(hours=1)
    body = api.get(URL).json()

    assert (body["status"], body["run"]) == ("failed", None)
    assert backtests(db)[0].error == "interrupted"


def test_backtest_needs_history(api: TestClient, provider: FakeProvider) -> None:
    store_prices(api, provider, days=255)

    response = api.post(URL)

    assert (response.status_code, response.json()) == (422, {"error": "insufficient_history"})


def test_unknown_symbol(api: TestClient, db: Session) -> None:
    assert api.get("/api/v1/forecast/ZZZZ/backtest").status_code == 404


def test_stored_forecasts_are_scored_when_their_horizon_has_passed(
    api: TestClient, provider: FakeProvider, db: Session
) -> None:
    store_prices(api, provider, days=400)
    later = list(db.scalars(select(MarketPrice).order_by(MarketPrice.date.desc()).limit(10)))
    for row in later:
        db.expunge(row)
        make_transient(row)
    db.execute(delete(MarketPrice).where(MarketPrice.date >= later[-1].date))
    db.commit()
    forecast = api.get("/api/v1/forecast/NVDA", params={"model": "gbm", "horizon": 7}).json()
    assert api.get(URL).json()["live"] == []  # not matured: no newer closes yet

    db.add_all(later)
    db.commit()
    body = api.get(URL).json()
    api.get(URL)

    [live] = body["live"]
    assert (live["model"], live["horizon"], live["metrics"]["count"]) == ("gbm", 7, 1)
    [evaluation] = db.scalars(select(ForecastEvaluation)).all()
    dates = sorted(r.date for r in later)
    assert evaluation.realised_on == dates[6]  # 7 trading days after the cut-off
    assert forecast["data_as_of"] < evaluation.realised_on.isoformat()
    assert db.scalar(select(func.count()).select_from(ForecastEvaluation)) == 1  # scored once


def test_benchmark_strategies(api: TestClient, provider: FakeProvider, db: Session) -> None:
    store_prices(api, provider, days=400)

    body = api.get(STRATEGIES, params={"years": 1, "fee": "0", "slippage": "0"}).json()

    assert (body["years"], body["mode"], body["currency"]) == (1, "staged", "USD")
    assert (body["contributed"], body["months"], body["tranche"]) == ("10000.00", 12, "20.00")
    assert body["data_as_of"] == "2026-11-25"
    assert body["data_from"] >= "2025-11-25"
    closes = [
        float(c)
        for c in db.scalars(
            select(MarketPrice.adj_close)
            .where(MarketPrice.date >= date.fromisoformat(body["data_from"]))
            .order_by(MarketPrice.date)
        )
    ]
    by_name = {s["strategy"]: s for s in body["strategies"]}
    assert list(by_name) == ["buy_and_hold", "dca", "dip_buying"]
    hold = by_name["buy_and_hold"]
    assert D(hold["total_return"]) == D(repr((closes[-1] / closes[0] - 1) * 100)).quantize(
        D("0.01")
    )
    assert (hold["trades"], hold["costs"]) == (1, "0.00")
    assert by_name["dca"]["trades"] == 12

    costly = api.get(STRATEGIES, params={"years": 1, "fee": "10", "slippage": "1"}).json()
    hold_costly = costly["strategies"][0]
    assert D(hold_costly["final_value"]) < D(hold["final_value"])
    assert D(hold_costly["costs"]) > 10


def test_monthly_contributions(api: TestClient, provider: FakeProvider) -> None:
    store_prices(api, provider, days=400)

    body = api.get(STRATEGIES, params={"years": 1, "mode": "monthly", "monthly": "500"}).json()

    assert (body["mode"], body["months"], body["monthly"], body["tranche"]) == (
        "monthly",
        12,
        "500",
        None,
    )
    assert body["contributed"] == "6000.00"
    assert {s["contributed"] for s in body["strategies"]} == {"6000.00"}
    assert body["strategies"][1]["trades"] == 12

    full = api.get(STRATEGIES, params={"years": 1, "mode": "full"}).json()
    assert (full["months"], full["contributed"], full["strategies"][1]["trades"]) == (
        12,
        "10000.00",
        12,
    )


def test_strategies_need_the_whole_period(api: TestClient, provider: FakeProvider) -> None:
    store_prices(api, provider, days=400)

    assert api.get(STRATEGIES, params={"years": 3}).json() == {"error": "insufficient_history"}
    assert api.get(STRATEGIES, params={"years": 2}).status_code == 422
    assert api.get(STRATEGIES, params={"dip": "0"}).status_code == 422
    assert api.get(STRATEGIES, params={"months": 18}).status_code == 422
    assert api.get(STRATEGIES, params={"mode": "monthly", "monthly": "0"}).status_code == 422

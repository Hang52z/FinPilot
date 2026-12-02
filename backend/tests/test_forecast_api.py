from datetime import date, datetime, timedelta
from decimal import Decimal

import numpy as np
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.forecast.fitting import model_spec
from app.forecast.models import Forecast
from app.forecast.service import _result
from app.forecast.simulation import simulate
from tests.conftest import NOW, FakeProvider, bar, weekdays

URL = "/api/v1/forecast/NVDA"
D = Decimal


def store_prices(
    api: TestClient, provider: FakeProvider, days: int = 400, flat: bool = False
) -> None:
    """Stores `days` closes up to the test clock's market date, then loads them via the API."""
    rng = np.random.default_rng(0)
    steps = np.zeros(days) if flat else rng.normal(0.0005, 0.02, days)
    closes = 100 * np.exp(np.cumsum(steps))
    dates = weekdays(date(2026, 11, 25) - timedelta(days=int(days * 1.45)), days * 2)
    dates = [d for d in dates if d <= date(2026, 11, 25)][-days:]
    provider.add(
        "NVDA", "NVIDIA Corp", [bar(d, f"{c:.4f}") for d, c in zip(dates, closes, strict=True)]
    )
    api.get("/api/v1/market/stocks/NVDA")


def runs(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(Forecast)) or 0


def test_forecast_distribution_and_risk(
    api: TestClient, provider: FakeProvider, db: Session
) -> None:
    store_prices(api, provider)

    body = api.get(URL).json()

    assert (body["model"], body["used_model"], body["fallback"]) == ("garch", "garch", None)
    assert (body["horizon"], body["paths"]) == (30, 10000)
    assert body["data_as_of"] == "2026-11-25"
    assert body["created_at"].startswith(NOW.isoformat()[:19])
    assert body["validated"] is False
    assert 0 <= body["seed"] < 2**53  # exact in JavaScript clients
    assert body["source"] == "tiingo"
    q = [D(body["quantiles"][k]) for k in ("p5", "p25", "p50", "p75", "p95")]
    assert q == sorted(q)
    assert len(body["bands"]) == 30
    assert body["bands"][-1] | {"day": 30} == {"day": 30, **body["quantiles"]}
    assert D(body["cvar"]) >= D(body["var"]) > 0
    assert 0 < D(body["downside_probability"]) < D(body["probability_of_loss"]) < 100
    assert body["statistics"]["observations"] == 399
    assert set(body["parameters"]) >= {"mu", "omega", "alpha", "beta", "nu", "persistence"}
    assert body["target"] is None
    assert runs(db) == 1


def test_same_data_returns_the_stored_run(
    api: TestClient, provider: FakeProvider, db: Session
) -> None:
    store_prices(api, provider)

    first = api.get(URL, params={"model": "gbm"}).json()
    second = api.get(URL, params={"model": "gbm"}).json()

    assert first == second
    assert runs(db) == 1


def test_stored_run_is_reproducible_from_its_seed_and_parameters(
    api: TestClient, provider: FakeProvider, db: Session
) -> None:
    store_prices(api, provider)
    api.get(URL, params={"model": "bootstrap", "horizon": 7})
    row = db.scalars(select(Forecast)).one()
    closes = np.array([float(b.adj_close) for b in provider.bars["NVDA"]])

    spec = model_spec("bootstrap", row.parameters["model"], np.diff(np.log(closes)))
    again = _result(simulate(spec, row.horizon, row.paths, row.seed), float(row.last_close))

    assert again == row.result


def test_target_probabilities_end_versus_touch(api: TestClient, provider: FakeProvider) -> None:
    store_prices(api, provider)
    price = D(api.get(URL).json()["price"])

    above = api.get(URL, params={"target": str((price * D("1.1")).quantize(D("0.01")))}).json()
    below = api.get(URL, params={"target": str((price * D("0.9")).quantize(D("0.01")))}).json()
    again = api.get(URL, params={"target": str((price * D("1.1")).quantize(D("0.01")))}).json()

    for body in (above, below):
        t = body["target"]
        assert 0 < D(t["end_probability"]) <= D(t["touch_probability"]) < 100
    assert again["target"] == above["target"]  # the same paths are measured again


def test_new_data_adds_a_run_and_keeps_the_old_one(
    api: TestClient, provider: FakeProvider, db: Session, clock: list[datetime]
) -> None:
    store_prices(api, provider)
    first = api.get(URL).json()
    provider.bars["NVDA"].append(bar(date(2026, 11, 26), "150"))
    clock[0] = NOW + timedelta(days=1)
    api.get("/api/v1/market/stocks/NVDA")

    second = api.get(URL).json()

    assert (first["data_as_of"], second["data_as_of"]) == ("2026-11-25", "2026-11-26")
    assert second["price"] == "150.0000"
    assert runs(db) == 2
    stored = db.scalars(select(Forecast).order_by(Forecast.id)).first()
    assert stored is not None and stored.result["quantiles"] == first["quantiles"]


def test_other_horizons_reuse_the_fit(api: TestClient, provider: FakeProvider) -> None:
    store_prices(api, provider)

    month = api.get(URL, params={"horizon": 30}).json()
    week = api.get(URL, params={"horizon": 7, "paths": 1000}).json()

    assert month["parameters"] == week["parameters"]
    assert len(week["bands"]) == 7
    assert week["seed"] != month["seed"]


def test_garch_falls_back_when_it_cannot_be_fitted(api: TestClient, provider: FakeProvider) -> None:
    store_prices(api, provider, flat=True)

    body = api.get(URL).json()

    assert (body["model"], body["used_model"], body["fallback"]) == (
        "garch",
        "gbm",
        "garch_fit_failed",
    )
    assert body["quantiles"]["p5"] == body["quantiles"]["p95"] == body["price"]


def test_short_history_is_refused(api: TestClient, provider: FakeProvider) -> None:
    store_prices(api, provider, days=200)

    response = api.get(URL)

    assert (response.status_code, response.json()) == (422, {"error": "insufficient_history"})


def test_unknown_symbol(api: TestClient) -> None:
    response = api.get(URL)
    assert (response.status_code, response.json()) == (404, {"error": "symbol_not_found"})


def test_invalid_parameters(api: TestClient) -> None:
    cases = [
        ({"horizon": 10}, "query.horizon"),
        ({"model": "lstm"}, "query.model"),
        ({"paths": 500}, "query.paths"),
        ({"paths": 1500}, "query.paths"),
        ({"paths": 200000}, "query.paths"),
        ({"target": 0}, "query.target"),
        ({"target": "abc"}, "query.target"),
    ]
    for params, field in cases:
        response = api.get(URL, params=params)
        assert response.status_code == 422, params
        assert response.json() == {"error": "invalid_request", "fields": [field]}, params

from datetime import date

from fastapi.testclient import TestClient

from tests.conftest import FakeProvider, bar, weekdays

URL = "/api/v1/alerts"


def nvda(provider: FakeProvider) -> None:
    provider.add("NVDA", "NVIDIA Corp", [bar(d, "150") for d in weekdays(date(2026, 11, 2), 18)])


def test_create_list_update_and_delete(api: TestClient, provider: FakeProvider) -> None:
    nvda(provider)
    created = api.post(URL, json={"kind": "price_above", "symbol": "nvda", "threshold": "160"})
    assert created.status_code == 201
    alert = created.json()
    assert (alert["symbol"], alert["threshold"], alert["enabled"]) == ("NVDA", "160", True)
    assert (alert["cooldown_days"], alert["last_fired_on"]) == (1, None)

    portfolio = api.post(URL, json={"kind": "concentration", "threshold": "30"}).json()
    earnings = api.post(URL, json={"kind": "earnings", "symbol": "NVDA"}).json()
    assert [a["kind"] for a in api.get(URL).json()["alerts"]] == [
        "price_above",
        "concentration",
        "earnings",
    ]
    assert (portfolio["symbol"], earnings["threshold"]) == (None, None)

    changed = api.patch(f"{URL}/{alert['id']}", json={"enabled": False, "threshold": "170"})
    assert (changed.json()["enabled"], changed.json()["threshold"]) == (False, "170")
    bad = api.patch(f"{URL}/{alert['id']}", json={"threshold": "0"})
    assert (bad.status_code, bad.json()) == (422, {"error": "invalid_threshold"})

    assert api.delete(f"{URL}/{alert['id']}").status_code == 204
    missing = api.delete(f"{URL}/{alert['id']}")
    assert (missing.status_code, missing.json()) == (404, {"error": "alert_not_found"})


def test_invalid_alerts(api: TestClient, provider: FakeProvider) -> None:
    nvda(provider)
    for body in (
        {"kind": "price_above", "threshold": "160"},  # no symbol
        {"kind": "concentration", "symbol": "NVDA", "threshold": "30"},  # portfolio-wide
        {"kind": "earnings", "symbol": "NVDA", "threshold": "1"},  # no threshold
        {"kind": "drawdown", "symbol": "NVDA"},  # needs one
        {"kind": "downside", "symbol": "NVDA", "threshold": "120"},  # a percent
        {"kind": "price_below", "symbol": "NVDA", "threshold": "-1"},
        {"kind": "change_pct", "symbol": "NVDA", "threshold": "5", "cooldown_days": 0},
        {"kind": "news", "symbol": "NVDA", "threshold": "5"},
    ):
        assert api.post(URL, json=body).status_code == 422, body
    unknown = api.post(URL, json={"kind": "price_above", "symbol": "ZZZZ", "threshold": "1"})
    assert (unknown.status_code, unknown.json()) == (404, {"error": "symbol_not_found"})

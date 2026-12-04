import math
from datetime import date
from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import FakeProvider, bar, weekdays

URL = "/api/v1/portfolio"
TX = f"{URL}/transactions"
D = Decimal
DAYS = weekdays(date(2025, 11, 3), 270)  # through 2026-11-13, before NOW


def closes(base: float) -> list[str]:
    return [f"{base + 10 * math.sin(i / 7):.2f}" for i in range(len(DAYS))]


def stocks(provider: FakeProvider, split_on: date | None = None) -> None:
    for symbol, base in (("NVDA", 150.0), ("AMD", 100.0)):
        bars = [
            bar(d, c, split="2" if symbol == "NVDA" and d == split_on else "1")
            for d, c in zip(DAYS, closes(base), strict=True)
        ]
        provider.add(symbol, f"{symbol} Inc", bars)


counter = iter(range(10**6))


def record(api: TestClient, **fields: Any) -> Any:
    body = {"request_id": f"req-{next(counter):08d}", **fields}
    return api.post(TX, json=body)


def buy(api: TestClient, symbol: str, quantity: str, price: str, **extra: Any) -> Any:
    fields = {"kind": "buy", "trade_date": "2026-01-05", "symbol": symbol}
    return record(api, **fields, quantity=quantity, price=price, fx_rate="1.5", **extra)


def test_empty_portfolio_in_aud(api: TestClient) -> None:
    body = api.get(URL).json()

    assert (body["base_currency"], body["transactions"], body["holdings"]) == ("AUD", 0, [])
    assert body["totals"]["total_value"] == "0.00"
    assert (body["risk"], body["risk_unavailable"], body["concentration"]) == (None, None, None)
    assert api.get(TX).json() == {"base_currency": "AUD", "transactions": []}


def test_base_currency_changes_only_while_empty(api: TestClient, provider: FakeProvider) -> None:
    stocks(provider)
    assert api.patch(URL, json={"base_currency": "USD"}).status_code == 204
    assert api.get(URL).json()["base_currency"] == "USD"
    assert api.patch(URL, json={"base_currency": "usd"}).status_code == 422

    assert buy(api, "NVDA", "1", "150").json()["fx_rate"] == "1"  # same currency: rate 1
    response = api.patch(URL, json={"base_currency": "AUD"})

    assert (response.status_code, response.json()) == (409, {"error": "portfolio_not_empty"})


def test_record_trades_once_and_value_them(api: TestClient, provider: FakeProvider) -> None:
    stocks(provider)
    deposit = record(api, kind="deposit", trade_date="2026-01-02", amount="10000")
    assert deposit.status_code == 201
    no_rate = record(
        api, kind="buy", trade_date="2026-01-05", symbol="nvda", quantity="10", price="140"
    )
    assert (no_rate.status_code, no_rate.json()) == (422, {"error": "fx_rate_required"})

    body = {"kind": "buy", "trade_date": "2026-01-05", "symbol": "NVDA", "quantity": "10"}
    body |= {"price": "140", "fee": "5", "fx_rate": "1.5", "request_id": "same-request"}
    first, again = api.post(TX, json=body), api.post(TX, json=body)

    assert (first.status_code, again.status_code) == (201, 200)
    assert first.json() == again.json()
    t = first.json()
    assert (t["symbol"], t["quantity"], t["price"], t["currency"]) == ("NVDA", "10", "140", "USD")
    assert t["cash_change"] == "-2107.50"  # (1400 + 5) * 1.5
    assert len(api.get(TX).json()["transactions"]) == 2

    summary = api.get(URL).json()
    (h,) = summary["holdings"]
    last = D(closes(150.0)[-1])
    assert (h["quantity"], h["average_cost"], h["cost_base"]) == ("10", "140.5000", "2107.50")
    assert (D(h["price"]), h["price_date"]) == (last, "2026-11-13")
    assert D(h["value"]) == last * 10
    assert h["value_base"] is None and h["weight"] is None  # no current USD rate yet
    assert summary["fx_missing"] == ["USD"]
    assert summary["risk_unavailable"] == "fx_rate_missing"
    assert summary["totals"]["cash"] == "7892.50"
    assert summary["totals"]["total_value"] is None

    rate = api.put(f"{URL}/fx/USD", json={"rate": "1.6", "as_of": "2026-11-13"})
    assert rate.status_code == 200
    summary = api.get(URL).json()
    (h,) = summary["holdings"]
    totals = summary["totals"]
    value_base = (last * 10 * D("1.6")).quantize(D("0.01"))
    assert D(h["value_base"]) == value_base
    assert D(h["gain_base"]) == value_base - D("2107.50")
    assert D(totals["total_value"]) == value_base + D("7892.50")
    assert abs(D(h["weight"]) + D(totals["cash_weight"]) - 100) <= D("0.01")
    assert summary["fx_missing"] == []
    assert summary["fx_rates"][0]["rate"] == "1.6"


def test_risk_and_concentration(api: TestClient, provider: FakeProvider) -> None:
    stocks(provider)
    buy(api, "NVDA", "10", "150")
    buy(api, "AMD", "10", "100")
    api.put(f"{URL}/fx/USD", json={"rate": "1.5", "as_of": "2026-11-13"})

    body = api.get(URL).json()
    risk = body["risk"]

    assert body["risk_unavailable"] is None
    assert risk["observations"] == 261  # one year of common closes, minus the first
    assert (risk["data_as_of"], body["prices_as_of"], body["source"]) == (
        "2026-11-13",
        "2026-11-13",
        "tiingo",
    )
    assert D(risk["volatility"]) > 0 and D(risk["var"]) > 0
    assert D(risk["cvar"]) >= D(risk["var"])
    total = D(body["totals"]["total_value"])
    assert D(risk["var_amount"]) == (D(risk["var"]) / 100 * total).quantize(D("0.01"))
    conc = body["concentration"]
    assert conc["largest_symbol"] == body["holdings"][0]["symbol"] == "NVDA"
    assert 1 < D(conc["effective_holdings"]) < 2


def test_sales_never_exceed_holdings(api: TestClient, provider: FakeProvider) -> None:
    stocks(provider)
    bought = buy(api, "NVDA", "10", "150").json()
    sell = {"kind": "sell", "trade_date": "2026-02-02", "symbol": "NVDA", "price": "160"}
    sell["fx_rate"] = "1.5"

    short = record(api, **sell, quantity="11")
    assert (short.status_code, short.json()) == (409, {"error": "insufficient_shares"})
    sold = record(api, **sell, quantity="6").json()

    # Lowering the purchase below what was sold later is refused; nothing changes.
    edit = {k: v for k, v in bought.items() if k in ("kind", "trade_date", "symbol", "price")}
    lowered = api.put(f"{TX}/{bought['id']}", json={**edit, "quantity": "5", "fx_rate": "1.5"})
    assert (lowered.status_code, lowered.json()) == (409, {"error": "insufficient_shares"})
    assert api.delete(f"{TX}/{bought['id']}").status_code == 409
    assert api.get(URL).json()["holdings"][0]["quantity"] == "4"

    raised = api.put(f"{TX}/{bought['id']}", json={**edit, "quantity": "20", "fx_rate": "1.5"})
    assert raised.status_code == 200
    assert api.get(URL).json()["holdings"][0]["quantity"] == "14"
    realized = D("6") * (D("160") - D("150")) * D("1.5")
    assert D(api.get(URL).json()["totals"]["realized"]) == realized

    assert api.delete(f"{TX}/{sold['id']}").status_code == 204
    assert api.delete(f"{TX}/{sold['id']}").json() == {"error": "transaction_not_found"}
    assert api.get(URL).json()["totals"]["realized"] == "0.00"


def test_splits_after_a_purchase(api: TestClient, provider: FakeProvider) -> None:
    stocks(provider, split_on=date(2026, 6, 1))
    buy(api, "NVDA", "10", "150")

    (h,) = api.get(URL).json()["holdings"]

    assert (h["quantity"], h["average_cost"]) == ("20", "75.0000")
    sell = {"kind": "sell", "trade_date": "2026-07-01", "symbol": "NVDA", "price": "80"}
    assert record(api, **sell, quantity="15", fx_rate="1.5").status_code == 201


def test_invalid_transactions(api: TestClient, provider: FakeProvider) -> None:
    stocks(provider)
    cases = [
        ({"kind": "buy", "trade_date": "2026-01-05", "symbol": "NVDA", "quantity": "1"}, 422),
        ({"kind": "deposit", "trade_date": "2026-01-05", "amount": "10", "symbol": "NVDA"}, 422),
        ({"kind": "deposit", "trade_date": "2026-01-05", "amount": "-10"}, 422),
        ({"kind": "deposit", "trade_date": "2026-01-05", "amount": "1.001"}, 422),
        ({"kind": "gift", "trade_date": "2026-01-05", "amount": "10"}, 422),
    ]
    for body, code in cases:
        assert record(api, **body).status_code == code, body

    future = record(api, kind="deposit", trade_date="2026-11-26", amount="10")
    assert (future.status_code, future.json()) == (422, {"error": "invalid_date"})
    unknown = buy(api, "ZZZZ", "1", "1")
    assert (unknown.status_code, unknown.json()) == (404, {"error": "symbol_not_found"})
    same = api.put(f"{URL}/fx/AUD", json={"rate": "1", "as_of": "2026-11-13"})
    assert (same.status_code, same.json()) == (422, {"error": "same_currency"})
    assert api.get(TX).json()["transactions"] == []


def test_scenario_is_stateless(api: TestClient) -> None:
    body = {
        "price": "100",
        "budget": "10000",
        "shares": "10",
        "average_cost": "120",
        "cash": "5000",
        "steps": [{"price": "90", "amount": "2000"}, {"price": "80", "amount": "2000"}],
        "max_exposure": "50",
        "min_cash": "1000",
    }

    result = api.post(f"{URL}/scenario", json=body).json()

    assert [s["price"] for s in result["steps"]] == ["90", "80"]
    assert result["steps"][0]["after"] == {
        "shares": "32.22222222",
        "average_cost": "99.3103",
        "cash": "3000.00",
    }
    assert [level["price"] for level in result["levels"]] == [
        "100.0000",
        "90.0000",
        "80.0000",
        "40.0000",
    ]
    hold = result["levels"][2]["outcomes"]["hold"]
    assert (hold["gain"], hold["exposure"]) == ("-400.00", "8.00")
    assert api.get(URL).json()["transactions"] == 0

    above = {**body, "steps": [{"price": "100", "amount": "1"}]}
    assert api.post(f"{URL}/scenario", json=above).status_code == 422
    no_cost = {**body, "average_cost": "0"}
    assert api.post(f"{URL}/scenario", json=no_cost).status_code == 422

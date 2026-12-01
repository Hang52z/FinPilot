from dataclasses import replace
from datetime import date
from decimal import Decimal

from fastapi.testclient import TestClient

from app.fundamentals.provider import CompanyRef
from app.valuation.dcf import Assumptions, dcf
from tests.conftest import NVDA_CIK, FakeFilingsProvider, FakeProvider, bar, weekdays

URL = "/api/v1/valuation/NVDA"
D = Decimal


def with_price(api: TestClient, provider: FakeProvider, close: str = "180") -> None:
    """Stores NVIDIA closes through 2026-11-25, including the FY2026 year end (2026-01-25)."""
    days = weekdays(date(2026, 1, 19), 5) + weekdays(date(2026, 11, 2), 18)
    provider.add("NVDA", "NVIDIA Corp", [bar(d, close) for d in days])
    api.get("/api/v1/market/stocks/NVDA")


def assumptions(body: dict[str, object]) -> Assumptions:
    a = body["assumptions"]
    assert isinstance(a, dict)
    return Assumptions(
        growth=D(a["growth"]) / 100,
        high_growth_years=a["high_growth_years"],
        fade_years=a["fade_years"],
        discount_rate=D(a["discount_rate"]) / 100,
        terminal_growth=D(a["terminal_growth"]) / 100,
    )


# DCF -----------------------------------------------------------------------------------------


def test_dcf_from_reported_cash_flow_and_shares(api: TestClient, provider: FakeProvider) -> None:
    with_price(api, provider)

    body = api.get(URL).json()

    assert (body["symbol"], body["currency"], body["source"]) == ("NVDA", "USD", "sec")
    assert (body["price"], body["price_date"]) == ("180.0000", "2026-11-25")
    assert body["base_cash_flow"]["basis"] == "ttm"
    assert body["base_cash_flow"]["end"] == "2026-07-26"
    assert body["shares"]["reported"]["concept"] == "EntityCommonStockSharesOutstanding"
    assert body["shares"]["split_adjusted"] == "24100000000"
    net = body["net_cash"]
    assert D(net["value"]) == D(net["cash"]["value"]) - D(net["debt"]["value"])
    assert body["unavailable"] is None
    assert body["assumptions"] == body["defaults"]

    expected = dcf(
        D(body["base_cash_flow"]["value"]),
        D(net["value"]),
        D(body["shares"]["split_adjusted"]),
        assumptions(body),
    ).per_share
    result = body["dcf"]
    assert result["per_share"] == str(expected.quantize(D("0.01")))
    assert D(result["upside"]) == ((expected / 180 - 1) * 100).quantize(D("0.01"))
    assert len(result["years"]) == 10


def test_default_growth_falls_back_without_three_years_of_revenue(
    api: TestClient, provider: FakeProvider
) -> None:
    with_price(api, provider)

    body = api.get(URL).json()

    # The trimmed fixture starts in 2024, so there is no three-year revenue history.
    assert body["reverse_dcf"]["revenue_cagr_3y"] is None
    assert body["defaults"] == {
        "growth": "5",
        "high_growth_years": 5,
        "fade_years": 5,
        "discount_rate": "9",
        "terminal_growth": "2.5",
    }
    assert body["limits"]["discount_rate"] == {"min": "1", "max": "30"}


def test_scenarios_and_sensitivity_center_on_the_base_case(
    api: TestClient, provider: FakeProvider
) -> None:
    with_price(api, provider)

    body = api.get(URL, params={"growth": 12}).json()

    bear, base, bull = body["scenarios"]
    assert [s["name"] for s in (bear, base, bull)] == ["bear", "base", "bull"]
    assert [s["growth"] for s in (bear, base, bull)] == ["7", "12", "17"]
    assert base["per_share"] == body["dcf"]["per_share"]
    assert D(bear["per_share"]) < D(base["per_share"]) < D(bull["per_share"])
    table = body["sensitivity"]
    assert table["discount_rates"] == ["7", "8", "9", "10", "11"]
    assert table["terminal_growths"] == ["1.5", "2.0", "2.5", "3.0", "3.5"]
    assert table["per_share"][2][2] == body["dcf"]["per_share"]


def test_assumptions_change_the_value_and_reproduce_it(
    api: TestClient, provider: FakeProvider
) -> None:
    with_price(api, provider)
    params = {
        "growth": "15.5",
        "high_growth_years": 7,
        "fade_years": 3,
        "discount_rate": 10,
        "terminal_growth": 3,
    }

    first = api.get(URL, params=params).json()
    second = api.get(URL, params=params).json()
    default = api.get(URL).json()

    assert first["assumptions"] == {
        "growth": "15.5",
        "high_growth_years": 7,
        "fade_years": 3,
        "discount_rate": "10",
        "terminal_growth": "3",
    }
    assert len(first["dcf"]["years"]) == 10
    assert first["dcf"]["per_share"] != default["dcf"]["per_share"]
    first.pop("computed_at"), second.pop("computed_at")
    assert first == second


def test_sensitivity_leaves_out_undefined_cells(api: TestClient, provider: FakeProvider) -> None:
    with_price(api, provider)

    body = api.get(URL, params={"discount_rate": 3, "terminal_growth": "2.5"}).json()

    # Discount rates 1% and 2% are not above terminal growth of 2.5% or more.
    rows = body["sensitivity"]["per_share"]
    assert [row[0] for row in rows] == [None] * 5
    assert rows[2][2] == body["dcf"]["per_share"]


def test_invalid_assumptions_name_the_field(api: TestClient) -> None:
    cases = [
        ({"terminal_growth": 9}, "query.terminal_growth"),  # above the 5% limit
        ({"discount_rate": 2}, "query.terminal_growth"),  # default 2.5% is not below 2%
        ({"discount_rate": 6, "terminal_growth": 6}, "query.terminal_growth"),
        ({"discount_rate": 0}, "query.discount_rate"),
        ({"growth": "abc"}, "query.growth"),
        ({"growth": "1.234"}, "query.growth"),
        ({"high_growth_years": 0}, "query.high_growth_years"),
        ({"fade_years": 16}, "query.fade_years"),
    ]
    for params, field in cases:
        response = api.get(URL, params=params)
        assert response.status_code == 422, params
        assert response.json() == {"error": "invalid_request", "fields": [field]}, params


# Reverse DCF -----------------------------------------------------------------------------------


def test_implied_growth_values_the_company_at_its_price(
    api: TestClient, provider: FakeProvider
) -> None:
    with_price(api, provider)

    implied = api.get(URL).json()["reverse_dcf"]["implied_growth"]
    at_implied = api.get(URL, params={"growth": implied}).json()["dcf"]

    assert implied is not None
    assert abs(D(at_implied["upside"])) < D("0.1")


def test_without_a_stored_price(api: TestClient) -> None:
    body = api.get(URL).json()

    assert body["price"] is None
    assert body["dcf"]["per_share"] is not None
    assert body["dcf"]["upside"] is None
    assert body["reverse_dcf"]["implied_growth"] is None
    assert body["relative"]["pe"]["current"] is None


def test_negative_cash_flow_has_no_dcf(
    api: TestClient, provider: FakeProvider, sec: FakeFilingsProvider
) -> None:
    sec.facts[NVDA_CIK] = [
        replace(f, value=-f.value)
        if f.concept == "NetCashProvidedByUsedInOperatingActivities"
        else f
        for f in sec.facts[NVDA_CIK]
    ]
    with_price(api, provider)

    body = api.get(URL).json()

    assert (body["dcf"], body["unavailable"]) == (None, "negative_cash_flow")
    assert (body["scenarios"], body["sensitivity"]) == ([], None)
    assert body["reverse_dcf"]["implied_growth"] is None
    assert body["relative"]["pe"]["current"] is not None


def test_registrant_without_statements(api: TestClient, sec: FakeFilingsProvider) -> None:
    sec.companies["SPY"] = CompanyRef(884394, "SPDR S&P 500 ETF TRUST")

    body = api.get("/api/v1/valuation/SPY").json()

    assert (body["dcf"], body["unavailable"]) == (None, "no_shares")
    assert body["relative"]["years"] == []


def test_unknown_company(api: TestClient) -> None:
    response = api.get("/api/v1/valuation/ZZZZ")
    assert (response.status_code, response.json()) == (404, {"error": "company_not_found"})


# Relative valuation ----------------------------------------------------------------------------


def test_historical_multiples_use_the_year_end_close(
    api: TestClient, provider: FakeProvider
) -> None:
    with_price(api, provider)

    relative = api.get(URL).json()["relative"]

    fy2026 = next(y for y in relative["years"] if y["fiscal_year"] == 2026)
    # FY2026 ended Sunday 2026-01-25; the last close before it was Friday 2026-01-23.
    assert fy2026["price"] == "180.0000"
    market_cap = D(fy2026["market_cap"])
    assert fy2026["pe"] == str((market_cap / D(120067000000)).quantize(D("0.01")))
    # Earlier years have no stored close.
    assert all(y["price"] is None for y in relative["years"] if y["fiscal_year"] < 2026)
    pe = relative["pe"]
    assert pe["median"] == pe["low"] == pe["high"] == fy2026["pe"]
    assert pe["current"] is not None
    assert pe["implied_per_share"] is not None


# Peers -----------------------------------------------------------------------------------------


def test_peer_multiples_and_implied_value(
    api: TestClient, provider: FakeProvider, sec: FakeFilingsProvider
) -> None:
    with_price(api, provider)
    # A peer reporting the same figures at a lower price.
    sec.companies["PEER"] = CompanyRef(1, "PEER CORP")
    sec.facts[1] = sec.facts[NVDA_CIK]
    provider.add("PEER", "Peer Corp", [bar(d, "90") for d in weekdays(date(2026, 11, 2), 18)])
    own = api.get("/api/v1/fundamentals/NVDA").json()["valuation"]

    body = api.get(f"{URL}/peers", params={"symbols": ["peer", "NVDA", "PEER", "ZZZZ"]}).json()

    assert body["symbol"] == "NVDA"
    peer, missing = body["peers"]  # the company itself and duplicates are left out
    assert (peer["symbol"], peer["name"], peer["error"]) == ("PEER", "PEER CORP", None)
    assert abs(D(peer["pe"]) - D(own["pe"]) / 2) <= D("0.01")
    assert (missing["symbol"], missing["error"], missing["pe"]) == (
        "ZZZZ",
        "symbol_not_found",
        None,
    )
    # At half the multiple, the company is worth half its price.
    assert body["pe"]["median"] == peer["pe"]
    assert abs(D(body["pe"]["implied_per_share"]) - 90) < 1


def test_peer_list_limits(api: TestClient) -> None:
    too_many = api.get(f"{URL}/peers", params={"symbols": list("ABCDEF")})
    none = api.get(f"{URL}/peers")
    invalid = api.get(f"{URL}/peers", params={"symbols": ["BAD SYMBOL"]})

    assert too_many.json() == {"error": "invalid_request", "fields": ["query.symbols"]}
    assert none.json() == {"error": "invalid_request", "fields": ["query.symbols"]}
    assert (invalid.status_code, invalid.json()["error"]) == (422, "invalid_symbol")

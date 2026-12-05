"""Every tool against the services and stored data it adapts."""

from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.agent.router import Deps
from app.agent.service import Limits
from app.agent.tools import Services, call
from app.auth.service import CurrentUser
from tests.conftest import NOW, FakeFilingsProvider, FakeProvider
from tests.test_forecast_api import store_prices


def now() -> datetime:
    return NOW


@pytest.fixture
def services(
    api: TestClient,
    db: Session,
    provider: FakeProvider,
    sec: FakeFilingsProvider,
    user: CurrentUser,
) -> Services:
    store_prices(api, provider)
    return Deps(None, Limits(), now, provider, sec, user.id).services(db)


def test_market_tools(services: Services) -> None:
    quote = call(services, "get_stock_quote", {"symbol": "nvda"}).output
    assert quote is not None
    assert (quote.data["symbol"], quote.data["date"]) == ("NVDA", "2026-11-25")
    assert quote.card is not None and quote.card["type"] == "quote"

    history = call(services, "get_stock_history", {"symbol": "NVDA", "range": "1M"}).output
    assert history is not None
    assert history.data["to"] == "2026-11-25" and history.data["closes"] > 15
    assert [s.json() for s in history.sources] == [
        {"tool": "history", "source": "tiingo", "symbol": "NVDA", "as_of": "2026-11-25"}
    ]


def test_research_tools(services: Services) -> None:
    financials = call(services, "get_company_financials", {"symbol": "NVDA"}).output
    assert financials is not None
    periods = financials.data["periods"]
    assert 0 < len(periods) <= 4 and periods[-1]["accession"]
    assert financials.sources[0].source == "sec"

    filings = call(services, "get_company_filings", {"symbol": "NVDA"}).output
    assert filings is not None and 0 < len(filings.data["filings"]) <= 10

    valuation = call(services, "get_valuation", {"symbol": "NVDA", "growth": "10"}).output
    assert valuation is not None
    assert valuation.data["assumptions"]["growth"] == "10"
    assert "not price targets" in valuation.data["note"]
    bad = call(services, "get_valuation", {"symbol": "NVDA", "terminal_growth": "20"})
    assert bad.error == "invalid_arguments"


def test_model_tools(services: Services) -> None:
    result = call(
        services, "get_price_forecast", {"symbol": "NVDA", "horizon_days": 7, "target_price": 90}
    )
    forecast = result.output
    assert forecast is not None
    assert forecast.data["validated"] is False
    assert "NOT validated" in forecast.data["note"]
    assert forecast.data["target"]["touch_probability_pct"] is not None
    assert forecast.card is not None and len(forecast.card["bands"]) == 7

    performance = call(services, "get_model_performance", {"symbol": "NVDA"}).output
    assert performance is not None
    assert performance.data == {"symbol": "NVDA", "status": "none", "run": None}


def test_portfolio_tools(api: TestClient, services: Services) -> None:
    trade = {"kind": "buy", "trade_date": "2026-06-01", "symbol": "NVDA"}
    body = {"request_id": "agent-tools-1", **trade, "quantity": "10", "price": "100"}
    assert api.post("/api/v1/portfolio/transactions", json={**body, "fx_rate": "1.5"}).is_success

    portfolio = call(services, "get_portfolio", {}).output
    assert portfolio is not None
    assert portfolio.data["holdings"][0]["quantity"] == "10"
    assert portfolio.data["missing_exchange_rates"] == ["USD"]

    price = services.market.stock("NVDA").last_close
    assert price is not None
    targets = [{"price": str(round(price.close * 9 / 10, 2)), "amount": "500"}]
    plan = {"symbol": "NVDA", "cash": "1000", "targets": targets}
    scenario = call(services, "simulate_position_strategy", plan).output
    assert scenario is not None
    assert scenario.data["start"] == {"shares": "10", "cash": "1000"}
    assert set(scenario.data["levels"][0]["outcomes"]) == {"hold", "plan", "now"}

    above = [{"price": str(price.close + 1), "amount": "500"}]
    result = call(services, "simulate_position_strategy", {**plan, "targets": above})
    assert result.error == "invalid_arguments"

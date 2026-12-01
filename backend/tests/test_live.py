"""Calls the real providers. Opt-in, not run in CI:
`TIINGO_API_KEY=... SEC_USER_AGENT="FinPilot you@example.com" pytest -m live`.
"""

import os
from datetime import date, timedelta

import httpx
import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.core.db import get_engine
from app.fundamentals.metrics import build_periods
from app.fundamentals.sec import SecProvider
from app.market.quota import ProviderLimits, UsageGuard
from app.market.tiingo import TiingoProvider

pytestmark = pytest.mark.live


@pytest.fixture
def tiingo(db: Session) -> TiingoProvider:
    key = os.environ.get("TIINGO_API_KEY")
    if not key:
        pytest.fail("live tests need TIINGO_API_KEY")
    guard = UsageGuard(
        sessionmaker(bind=get_engine()), "tiingo", ProviderLimits(50, 1000, 500, 10**9)
    )
    return TiingoProvider(key, guard, httpx.Client(base_url="https://api.tiingo.com", timeout=10))


def test_nvda_search_and_recent_prices(tiingo: TiingoProvider) -> None:
    assert any(r.symbol == "NVDA" for r in tiingo.search("nvidia"))
    bars = tiingo.get_daily_bars("NVDA", date.today() - timedelta(days=10), date.today())
    assert bars and all(b.close > 0 for b in bars)


def test_nvda_filings_and_reported_revenue(db: Session) -> None:
    agent = os.environ.get("SEC_USER_AGENT")
    if not agent:
        pytest.fail("live tests need SEC_USER_AGENT")
    guard = UsageGuard(sessionmaker(bind=get_engine()), "sec", ProviderLimits(60, 600))
    sec = SecProvider(agent, guard, httpx.Client(timeout=30))

    company = sec.lookup("NVDA")
    assert company is not None
    assert any(f.form == "10-K" for f in sec.get_filings(company.cik))
    annual = build_periods(sec.get_facts(company.cik), "annual", None)
    assert annual and annual[-1].values["revenue"].value > 0

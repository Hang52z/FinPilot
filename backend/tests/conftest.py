import json
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from app.auth.models import User
from app.auth.router import require_user
from app.auth.service import CurrentUser
from app.core.clock import get_clock
from app.core.db import get_engine
from app.fundamentals.provider import CompanyRef, Fact, Filing
from app.fundamentals.router import get_filings_provider
from app.fundamentals.sec import parse_facts, parse_filings
from app.main import create_app
from app.market import service as market_service
from app.market.provider import DailyBar, ProviderUnavailable, SearchResult, SecurityInfo
from app.market.router import get_provider

# Wednesday 2026-11-25 20:00 New York: after the 18:00 data-ready time.
NOW = datetime(2026, 11, 26, 1, 0, tzinfo=UTC)


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as c:
        yield c


@pytest.fixture
def db() -> Iterator[Session]:
    engine = get_engine()
    with engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE users, auth_sessions, audit_events,"
                " securities, market_prices, watchlists, provider_usage,"
                " companies, filings, financial_facts, forecasts, forecast_evaluations, backtests,"
                " portfolios, transactions, fx_rates, conversations, chat_messages, alerts,"
                " reports, notifications, notification_settings, push_devices RESTART IDENTITY"
            )
        )
    market_service.clear_search_cache()
    with sessionmaker(bind=engine)() as session:
        yield session


def bar(
    day: date, close: str, *, split: str = "1", div: str = "0", adj: str | None = None
) -> DailyBar:
    price = Decimal(close)
    return DailyBar(
        date=day,
        open=price,
        high=price + 1,
        low=price - 1,
        close=price,
        volume=1000,
        adj_open=price,
        adj_high=price + 1,
        adj_low=price - 1,
        adj_close=Decimal(adj) if adj else price,
        adj_volume=1000,
        div_cash=Decimal(div),
        split_factor=Decimal(split),
    )


def weekdays(start: date, count: int) -> list[date]:
    days: list[date] = []
    day = start
    while len(days) < count:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    return days


class FakeProvider:
    """In-memory MarketDataProvider that records calls."""

    name = "tiingo"

    def __init__(self) -> None:
        self.securities: dict[str, SecurityInfo] = {}
        self.bars: dict[str, list[DailyBar]] = {}
        self.search_results: list[SearchResult] = []
        self.calls: list[tuple[str, str]] = []
        self.unavailable = False

    def add(self, symbol: str, name: str, bars: list[DailyBar]) -> None:
        self.securities[symbol] = SecurityInfo(
            symbol, name, "NASDAQ", None, bars[0].date if bars else None, None
        )
        self.bars[symbol] = bars

    def _call(self, kind: str, arg: str) -> None:
        self.calls.append((kind, arg))
        if self.unavailable:
            raise ProviderUnavailable()

    def search(self, query: str) -> list[SearchResult]:
        self._call("search", query)
        return self.search_results

    def get_security(self, symbol: str) -> SecurityInfo:
        from app.market.provider import SymbolNotFound

        self._call("meta", symbol)
        if symbol not in self.securities:
            raise SymbolNotFound(symbol)
        return self.securities[symbol]

    def get_daily_bars(self, symbol: str, start: date, end: date) -> list[DailyBar]:
        self._call("prices", f"{symbol}:{start}")
        return [b for b in self.bars.get(symbol, []) if start <= b.date <= end]


@pytest.fixture
def provider() -> FakeProvider:
    return FakeProvider()


SEC_FIXTURES = Path(__file__).parent / "fixtures" / "sec"
NVDA_CIK = 1045810


def sec_fixture(name: str) -> dict[str, object]:
    data: dict[str, object] = json.loads((SEC_FIXTURES / name).read_text(), parse_float=Decimal)
    return data


class FakeFilingsProvider:
    """In-memory FilingsProvider serving real NVIDIA SEC data (trimmed); records calls."""

    name = "sec"

    def __init__(self) -> None:
        self.companies = {"NVDA": CompanyRef(NVDA_CIK, "NVIDIA CORP")}
        self.filings: dict[int, list[Filing]] = {
            NVDA_CIK: parse_filings(sec_fixture("submissions_nvda.json"))
        }
        self.facts: dict[int, list[Fact]] = {
            NVDA_CIK: parse_facts(sec_fixture("companyfacts_nvda.json"))
        }
        self.calls: list[tuple[str, str]] = []
        self.unavailable = False

    def _call(self, kind: str, arg: object) -> None:
        self.calls.append((kind, str(arg)))
        if self.unavailable:
            raise ProviderUnavailable()

    def lookup(self, symbol: str) -> CompanyRef | None:
        self._call("lookup", symbol)
        return self.companies.get(symbol)

    def get_filings(self, cik: int) -> list[Filing]:
        self._call("filings", cik)
        return self.filings.get(cik, [])

    def get_facts(self, cik: int) -> list[Fact]:
        self._call("facts", cik)
        return self.facts.get(cik, [])


@pytest.fixture
def sec() -> FakeFilingsProvider:
    return FakeFilingsProvider()


@pytest.fixture
def clock() -> list[datetime]:
    """Mutable current time: tests move it with `clock[0] = ...`."""
    return [NOW]


def add_user(db: Session, username: str) -> CurrentUser:
    """A user row (no password needed: API tests sign in through `signed_in`)."""
    user = User(username=username, password_hash="-", created_at=NOW, password_changed_at=NOW)
    db.add(user)
    db.commit()
    return CurrentUser(user.id, username, session_id=0)


@pytest.fixture
def user(db: Session) -> CurrentUser:
    return add_user(db, "tester")


@pytest.fixture
def signed_in(user: CurrentUser) -> list[CurrentUser]:
    """Who the `api` client acts as: tests switch users with `signed_in[0] = other`."""
    return [user]


@pytest.fixture
def api(
    db: Session,
    provider: FakeProvider,
    sec: FakeFilingsProvider,
    clock: list[datetime],
    signed_in: list[CurrentUser],
) -> Iterator[TestClient]:
    app = create_app()
    app.dependency_overrides[get_provider] = lambda: provider
    app.dependency_overrides[get_filings_provider] = lambda: sec
    now: Callable[[], datetime] = lambda: clock[0]  # noqa: E731
    app.dependency_overrides[get_clock] = lambda: now
    # Signing in is tested in test_auth.py.
    app.dependency_overrides[require_user] = lambda: signed_in[0]
    with TestClient(app) as c:
        yield c

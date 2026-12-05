from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.router import require_user
from app.auth.service import CurrentUser
from app.core.clock import get_clock
from app.fundamentals.models import CompanyFiling, FinancialFact
from app.fundamentals.provider import CompanyRef, Filing
from app.fundamentals.router import get_filings_provider
from app.main import create_app
from tests.conftest import NOW, NVDA_CIK, FakeFilingsProvider, FakeProvider, bar, weekdays

URL = "/api/v1/fundamentals/NVDA"


def count(db: Session, model: type[FinancialFact] | type[CompanyFiling]) -> int:
    return db.scalar(select(func.count()).select_from(model)) or 0


# Periods -----------------------------------------------------------------------------------


def test_annual_periods_are_traceable_to_filings(api: TestClient) -> None:
    body = api.get(URL).json()

    assert (body["symbol"], body["cik"], body["currency"], body["period"]) == (
        "NVDA",
        NVDA_CIK,
        "USD",
        "annual",
    )
    assert body["source"] == "sec"
    assert body["fetched_at"].startswith("2026-11-26T01:00")
    latest = body["periods"][-1]
    assert (latest["fiscal_year"], latest["fiscal_period"]) == (2026, "FY")
    # Report period and filing date are separate fields.
    assert (latest["start"], latest["end"], latest["filed"]) == (
        "2025-01-27",
        "2026-01-25",
        "2026-02-25",
    )
    assert latest["form"] == "10-K"
    assert latest["revenue"] == {
        "value": "215938000000",
        "concept": "Revenues",
        "accession": "0001045810-26-000021",
        "derived": False,
    }
    assert latest["free_cash_flow"]["derived"] is True
    assert latest["gross_margin"] == "71.07"
    assert latest["revenue_growth"] == "65.47"


def test_quarterly_periods(api: TestClient) -> None:
    body = api.get(URL, params={"period": "quarterly"}).json()

    labels = [(p["fiscal_year"], p["fiscal_period"]) for p in body["periods"]]
    assert labels[-4:] == [(2026, "Q3"), (2026, "Q4"), (2027, "Q1"), (2027, "Q2")]
    q4 = body["periods"][-3]
    assert q4["revenue"]["derived"] is True
    assert q4["eps_diluted"] is None  # per-share values cannot be derived, so none is shown
    assert all(
        80 <= (date.fromisoformat(p["end"]) - date.fromisoformat(p["start"])).days <= 100
        for p in body["periods"]
    )


def test_invalid_period_is_rejected(api: TestClient) -> None:
    response = api.get(URL, params={"period": "monthly"})
    assert (response.status_code, response.json()["error"]) == (422, "invalid_request")


# Valuation -----------------------------------------------------------------------------------


def test_valuation_uses_the_stored_daily_close(
    api: TestClient, provider: FakeProvider, sec: FakeFilingsProvider
) -> None:
    days = weekdays(date(2026, 11, 2), 18)
    provider.add("NVDA", "NVIDIA Corp", [bar(d, "180") for d in days])
    api.get("/api/v1/market/stocks/NVDA")

    valuation = api.get(URL).json()["valuation"]

    assert (valuation["price"], valuation["price_date"]) == ("180.0000", "2026-11-25")
    assert valuation["shares_outstanding"]["concept"] == "EntityCommonStockSharesOutstanding"
    assert valuation["shares_date"] == "2026-08-21"
    # 24.1 billion shares at $180; trailing four quarters through 2026-07-26.
    assert valuation["market_cap"] == "4338000000000"
    assert valuation["ttm_end"] == "2026-07-26"
    pe = Decimal(4338000000000) / Decimal(valuation["ttm_net_income"])
    assert valuation["pe"] == str(pe.quantize(Decimal("0.01")))
    assert valuation["price_to_fcf"] is not None
    assert [c for c in sec.calls if c[0] == "facts"] == [("facts", str(NVDA_CIK))]


def test_valuation_without_stored_prices_has_no_ratios(api: TestClient) -> None:
    valuation = api.get(URL).json()["valuation"]

    assert (valuation["price"], valuation["market_cap"], valuation["pe"]) == (None, None, None)
    assert valuation["ttm_net_income"] is not None


# Freshness and idempotency -------------------------------------------------------------------


def test_repeat_requests_do_not_call_sec(api: TestClient, sec: FakeFilingsProvider) -> None:
    api.get(URL)
    api.get(URL, params={"period": "quarterly"})
    api.get(f"{URL}/filings")

    assert [c[0] for c in sec.calls] == ["lookup", "filings", "facts"]


def test_stale_data_refreshes_filings_but_not_unchanged_facts(
    api: TestClient, db: Session, sec: FakeFilingsProvider, clock: list[datetime]
) -> None:
    api.get(URL)
    facts, filings = count(db, FinancialFact), count(db, CompanyFiling)
    clock[0] = NOW + timedelta(hours=7)

    api.get(URL)

    assert [c[0] for c in sec.calls] == ["lookup", "filings", "facts", "filings"]
    assert (count(db, FinancialFact), count(db, CompanyFiling)) == (facts, filings)


def test_new_periodic_report_refreshes_facts_without_duplicates(
    api: TestClient, db: Session, sec: FakeFilingsProvider, clock: list[datetime]
) -> None:
    api.get(URL)
    facts, filings = count(db, FinancialFact), count(db, CompanyFiling)
    later = NOW + timedelta(hours=7)
    new_10q = Filing(
        "0001045810-26-000099", "10-Q", later.date(), date(2026, 10, 25), later, "q.htm", ()
    )
    sec.filings[NVDA_CIK] = [new_10q, *sec.filings[NVDA_CIK]]
    clock[0] = later

    api.get(URL)

    assert [c[0] for c in sec.calls][-2:] == ["filings", "facts"]
    assert count(db, FinancialFact) == facts
    assert count(db, CompanyFiling) == filings + 1


def test_restated_values_replace_earlier_ones(
    api: TestClient, sec: FakeFilingsProvider, clock: list[datetime]
) -> None:
    api.get(URL)
    original = next(
        f
        for f in sec.facts[NVDA_CIK]
        if (f.concept, f.start, f.end) == ("Revenues", date(2025, 1, 27), date(2026, 1, 25))
    )
    amended = replace(
        original,
        value=Decimal("215000000000"),
        accession="0001045810-26-000100",
        form="10-K/A",
        filed=date(2026, 11, 26),
    )
    sec.facts[NVDA_CIK].append(amended)
    later = NOW + timedelta(hours=7)
    amendment = Filing(amended.accession, "10-K/A", later.date(), None, later, None, ())
    sec.filings[NVDA_CIK] = [amendment, *sec.filings[NVDA_CIK]]
    clock[0] = later

    fy2026 = api.get(URL).json()["periods"][-1]

    assert fy2026["revenue"]["value"] == "215000000000"
    assert fy2026["revenue"]["accession"] == amended.accession
    assert fy2026["filed"] == "2026-02-25"  # the period was first reported in the original 10-K


# Errors and fallback -------------------------------------------------------------------------


def test_stored_data_is_served_when_sec_fails(
    api: TestClient, sec: FakeFilingsProvider, clock: list[datetime]
) -> None:
    api.get(URL)
    sec.unavailable = True
    clock[0] = NOW + timedelta(days=1)

    response = api.get(URL)

    assert response.status_code == 200
    assert response.json()["fetched_at"].startswith("2026-11-26T01:00")


def test_sec_failure_with_nothing_stored(api: TestClient, sec: FakeFilingsProvider) -> None:
    sec.unavailable = True
    response = api.get(URL)
    assert (response.status_code, response.json()) == (503, {"error": "provider_unavailable"})


def test_registrant_without_financial_statements(api: TestClient, sec: FakeFilingsProvider) -> None:
    # Funds such as SPY are SEC registrants but file no 10-K or 10-Q.
    sec.companies["SPY"] = CompanyRef(884394, "SPDR S&P 500 ETF TRUST")

    body = api.get("/api/v1/fundamentals/SPY").json()

    assert (body["periods"], body["valuation"]["pe"], body["valuation"]["ttm_end"]) == (
        [],
        None,
        None,
    )


def test_symbol_without_sec_filings(api: TestClient) -> None:
    response = api.get("/api/v1/fundamentals/ZZZZ")
    assert (response.status_code, response.json()) == (404, {"error": "company_not_found"})


def test_invalid_symbol(api: TestClient) -> None:
    response = api.get("/api/v1/fundamentals/NV$DA")
    assert (response.status_code, response.json()) == (422, {"error": "invalid_symbol"})


def test_not_configured_without_user_agent(user: CurrentUser) -> None:
    app = create_app()
    app.dependency_overrides[require_user] = lambda: user
    app.dependency_overrides[get_filings_provider] = lambda: None
    with TestClient(app) as client:
        response = client.get(URL)
    assert (response.status_code, response.json()) == (503, {"error": "provider_not_configured"})


# Filings -----------------------------------------------------------------------------------


def test_filings_timeline_newest_first(api: TestClient) -> None:
    body = api.get(f"{URL}/filings").json()

    filings = body["filings"]
    assert {f["form"] for f in filings} == {"10-K", "10-Q", "8-K"}
    assert [f["filed"] for f in filings] == sorted((f["filed"] for f in filings), reverse=True)
    q2 = next(f for f in filings if f["accession"] == "0001045810-26-000075")
    assert (q2["form"], q2["filed"], q2["report_date"]) == ("10-Q", "2026-08-26", "2026-07-26")
    assert q2["url"].startswith(
        "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000075/"
    )
    assert q2["accepted_at"].startswith("2026-08-26T")
    release = next(f for f in filings if f["filed"] == "2026-11-17")
    assert release["items"] == ["2.02", "9.01"]
    assert body["source"] == "sec"


def test_concurrent_first_requests_sync_once(
    db: Session, sec: FakeFilingsProvider, user: CurrentUser
) -> None:
    app = create_app()
    app.dependency_overrides[require_user] = lambda: user
    app.dependency_overrides[get_filings_provider] = lambda: sec
    app.dependency_overrides[get_clock] = lambda: lambda: NOW
    with TestClient(app) as client, ThreadPoolExecutor(max_workers=4) as pool:
        paths = [URL, f"{URL}/filings", URL, f"{URL}/filings"]
        responses = list(pool.map(client.get, paths))

    assert [r.status_code for r in responses] == [200, 200, 200, 200]
    assert [c[0] for c in sec.calls].count("facts") == 1

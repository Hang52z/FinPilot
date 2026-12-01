from collections.abc import Iterator
from datetime import date
from decimal import Decimal

import httpx
import pytest

from app.fundamentals.metrics import build_periods
from app.fundamentals.sec import SecProvider, clear_tickers_cache, parse_facts, parse_filings
from app.market.provider import ProviderUnavailable, QuotaExceeded
from tests.conftest import NVDA_CIK, SEC_FIXTURES, sec_fixture
from tests.test_tiingo import RecordingGuard

UA = "FinPilot test@example.com"


@pytest.fixture(autouse=True)
def _fresh_tickers() -> Iterator[None]:
    clear_tickers_cache()
    yield
    clear_tickers_cache()


def make(handler: httpx.MockTransport, guard: RecordingGuard | None = None) -> SecProvider:
    return SecProvider(
        UA,
        guard or RecordingGuard(),  # type: ignore[arg-type]
        httpx.Client(transport=handler),
        sleep=lambda _: None,
    )


# Parsing real SEC responses --------------------------------------------------------------


def test_filings_keep_10k_10q_and_8k_only() -> None:
    filings = parse_filings(sec_fixture("submissions_nvda.json"))

    assert {f.form for f in filings} == {"10-K", "10-Q", "8-K"}
    earnings = next(f for f in filings if f.accession == "0001045810-26-000075")
    assert earnings.form == "10-Q"
    assert (earnings.filed, earnings.report_date) == (date(2026, 8, 26), date(2026, 7, 26))
    assert earnings.accepted_at is not None and earnings.accepted_at.tzinfo is not None
    release = next(f for f in filings if f.items == ("2.02", "9.01"))
    assert release.form == "8-K"


def test_facts_keep_exact_values_from_periodic_reports() -> None:
    facts = parse_facts(sec_fixture("companyfacts_nvda.json"))

    assert {f.form for f in facts} <= {"10-K", "10-Q", "10-K/A", "10-Q/A"}
    eps = [f for f in facts if f.concept == "EarningsPerShareDiluted"]
    assert eps and all(f.unit == "USD/shares" and isinstance(f.value, Decimal) for f in eps)
    shares = [f for f in facts if f.concept == "EntityCommonStockSharesOutstanding"]
    assert shares and all(f.start is None for f in shares)


def test_nvidia_reported_results() -> None:
    """Checks the pipeline against NVIDIA's published 10-K and 10-Q figures."""
    facts = parse_facts(sec_fixture("companyfacts_nvda.json"))

    fy2026 = build_periods(facts, "annual", None)[-1]
    assert (fy2026.fiscal_year, fy2026.end, fy2026.filed) == (
        2026,
        date(2026, 1, 25),
        date(2026, 2, 25),
    )
    assert fy2026.values["revenue"].value == Decimal("215938000000")
    assert fy2026.values["net_income"].value == Decimal("120067000000")
    assert fy2026.values["eps_diluted"].value == Decimal("4.90")

    quarters = {
        (p.fiscal_year, p.fiscal_period): p for p in build_periods(facts, "quarterly", None)
    }
    assert quarters[(2027, "Q2")].values["revenue"].value == Decimal("96221000000")
    q4 = quarters[(2026, "Q4")]
    assert q4.values["revenue"].derived is True
    assert q4.values["revenue"].value == Decimal("68127000000")
    assert "eps_diluted" not in q4.values


# HTTP behaviour --------------------------------------------------------------------------


def test_requests_identify_the_app_to_sec() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=(SEC_FIXTURES / "submissions_nvda.json").read_bytes())

    make(httpx.MockTransport(handler)).get_filings(NVDA_CIK)

    assert seen[0].headers["User-Agent"] == UA
    assert str(seen[0].url) == "https://data.sec.gov/submissions/CIK0001045810.json"


def test_ticker_lookup_downloads_the_list_once() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(200, content=(SEC_FIXTURES / "company_tickers.json").read_bytes())

    sec = make(httpx.MockTransport(handler))
    nvda = sec.lookup("NVDA")

    assert nvda is not None and nvda.cik == NVDA_CIK
    assert sec.lookup("BRK-B") is not None
    assert sec.lookup("SPY") is None  # ETFs are not SEC registrants with financial statements
    assert calls == ["https://www.sec.gov/files/company_tickers.json"]


def test_company_without_facts_has_none() -> None:
    sec = make(httpx.MockTransport(lambda _: httpx.Response(404)))
    assert sec.get_facts(NVDA_CIK) == []


def test_server_errors_are_retried() -> None:
    body = (SEC_FIXTURES / "companyfacts_nvda.json").read_bytes()
    responses = iter([httpx.Response(503), httpx.Response(200, content=body)])
    guard = RecordingGuard()

    facts = make(httpx.MockTransport(lambda _: next(responses)), guard).get_facts(NVDA_CIK)

    assert facts
    assert [r[2] for r in guard.records] == [503, 200]


def test_rejected_user_agent_is_unavailable() -> None:
    with pytest.raises(ProviderUnavailable):
        make(httpx.MockTransport(lambda _: httpx.Response(403))).get_filings(NVDA_CIK)


def test_rate_limit_is_quota_exceeded() -> None:
    with pytest.raises(QuotaExceeded):
        make(httpx.MockTransport(lambda _: httpx.Response(429))).get_filings(NVDA_CIK)


def test_quota_block_makes_no_request() -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json={})

    with pytest.raises(QuotaExceeded):
        make(httpx.MockTransport(handler), RecordingGuard(blocked=True)).get_facts(NVDA_CIK)
    assert calls == []

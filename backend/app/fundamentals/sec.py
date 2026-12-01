"""SEC EDGAR implementation of FilingsProvider (https://www.sec.gov/search-filings/edgar-application-programming-interfaces)."""

import json
import logging
import time
from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import httpx

from app.fundamentals.metrics import CONCEPT_UNITS
from app.fundamentals.provider import FILING_FORMS, PERIODIC_FORMS, CompanyRef, Fact, Filing
from app.market.provider import ProviderUnavailable, QuotaExceeded
from app.market.quota import UsageGuard

log = logging.getLogger(__name__)

TAXONOMIES = ("us-gaap", "dei")
TICKERS_TTL_SECONDS = 24 * 3600

_tickers: tuple[float, dict[str, CompanyRef]] | None = None


def clear_tickers_cache() -> None:
    global _tickers
    _tickers = None


def _date(value: str | None) -> date | None:
    return date.fromisoformat(value[:10]) if value else None


def parse_filings(body: dict[str, Any]) -> list[Filing]:
    """10-K, 10-Q and 8-K filings (with amendments) from `filings.recent`, newest first."""
    recent = body["filings"]["recent"]
    filings: list[Filing] = []
    for i, form in enumerate(recent["form"]):
        if form not in FILING_FORMS:
            continue
        accepted = recent["acceptanceDateTime"][i]
        items = recent["items"][i]
        filings.append(
            Filing(
                accession=recent["accessionNumber"][i],
                form=form,
                filed=date.fromisoformat(recent["filingDate"][i]),
                report_date=_date(recent["reportDate"][i]),
                accepted_at=datetime.fromisoformat(accepted) if accepted else None,
                primary_document=recent["primaryDocument"][i] or None,
                items=tuple(item for item in items.split(",") if item) if items else (),
            )
        )
    return filings


def parse_facts(body: dict[str, Any]) -> list[Fact]:
    """Values of the concepts FinPilot uses, from periodic reports, without duplicates."""
    facts: dict[tuple[str, str, date | None, date, str], Fact] = {}
    for taxonomy in TAXONOMIES:
        for concept, entry in body.get("facts", {}).get(taxonomy, {}).items():
            unit = CONCEPT_UNITS.get(concept)
            if unit is None:
                continue
            for row in entry.get("units", {}).get(unit, []):
                if row.get("form") not in PERIODIC_FORMS:
                    continue
                fact = Fact(
                    concept=concept,
                    unit=unit,
                    start=_date(row.get("start")),
                    end=date.fromisoformat(row["end"]),
                    value=Decimal(row["val"]),
                    accession=row["accn"],
                    form=row["form"],
                    filed=date.fromisoformat(row["filed"]),
                    fiscal_year=row.get("fy"),
                    fiscal_period=row.get("fp"),
                )
                facts.setdefault((concept, unit, fact.start, fact.end, fact.accession), fact)
    return list(facts.values())


class SecProvider:
    name = "sec"

    def __init__(
        self,
        user_agent: str,
        guard: UsageGuard,
        client: httpx.Client,
        data_url: str = "https://data.sec.gov",
        www_url: str = "https://www.sec.gov",
        retries: int = 2,
        backoff_seconds: float = 0.5,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._headers = {"User-Agent": user_agent, "Accept": "application/json"}
        self._guard = guard
        self._client = client
        self._data_url = data_url.rstrip("/")
        self._www_url = www_url.rstrip("/")
        self._retries = retries
        self._backoff = backoff_seconds
        self._sleep = sleep

    def lookup(self, symbol: str) -> CompanyRef | None:
        global _tickers
        if _tickers is None or _tickers[0] <= time.monotonic():
            rows = self._get("tickers", f"{self._www_url}/files/company_tickers.json")
            mapping = {
                str(r["ticker"]).upper(): CompanyRef(int(r["cik_str"]), str(r["title"]))
                for r in rows.values()
            }
            _tickers = (time.monotonic() + TICKERS_TTL_SECONDS, mapping)
        return _tickers[1].get(symbol)

    def get_filings(self, cik: int) -> list[Filing]:
        body = self._get("submissions", f"{self._data_url}/submissions/CIK{cik:010d}.json")
        return parse_filings(body) if body else []

    def get_facts(self, cik: int) -> list[Fact]:
        body = self._get("facts", f"{self._data_url}/api/xbrl/companyfacts/CIK{cik:010d}.json")
        return parse_facts(body) if body else []

    def _get(self, endpoint: str, url: str) -> Any:
        """JSON body, or None when SEC has nothing for this company (404)."""
        for attempt in range(self._retries + 1):
            last_attempt = attempt == self._retries
            self._guard.check(None)
            try:
                response = self._client.get(url, headers=self._headers)
            except httpx.TransportError as exc:
                self._guard.record(endpoint, None, 0, 0)
                log.warning("sec %s request failed: %s", endpoint, type(exc).__name__)
                if last_attempt:
                    raise ProviderUnavailable("network") from exc
                self._sleep(self._backoff * 2**attempt)
                continue

            self._guard.record(endpoint, None, response.status_code, len(response.content))
            if response.status_code == 200:
                return json.loads(response.text, parse_float=Decimal)
            if response.status_code == 404:
                return None
            if response.status_code == 429:
                raise QuotaExceeded("rate limited by provider")
            if response.status_code >= 500 and not last_attempt:
                self._sleep(self._backoff * 2**attempt)
                continue
            # 403 means SEC rejected the User-Agent or our request rate.
            log.warning("sec %s returned HTTP %s", endpoint, response.status_code)
            raise ProviderUnavailable(f"http {response.status_code}")
        raise ProviderUnavailable("retries exhausted")  # pragma: no cover

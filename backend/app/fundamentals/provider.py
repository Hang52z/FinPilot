"""Provider-neutral filings and financial-statement contract. Business code depends on this."""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Protocol

from fastapi import status

from app.core.errors import AppError

# Periodic reports that carry financial statements, and the current reports kept for the timeline.
PERIODIC_FORMS = frozenset({"10-K", "10-Q", "10-K/A", "10-Q/A", "10-KT", "10-QT", "10-KT/A"})
FILING_FORMS = PERIODIC_FORMS | {"8-K", "8-K/A"}


@dataclass(frozen=True)
class CompanyRef:
    cik: int
    name: str


@dataclass(frozen=True)
class Filing:
    accession: str
    form: str
    filed: date
    report_date: date | None
    accepted_at: datetime | None
    primary_document: str | None
    items: tuple[str, ...]


@dataclass(frozen=True)
class Fact:
    """One value as reported in one filing.

    `start` is None for point-in-time (balance sheet) values. `fiscal_year` and `fiscal_period`
    label the filing that reported the value, not necessarily the value's own period.
    """

    concept: str
    unit: str
    start: date | None
    end: date
    value: Decimal
    accession: str
    form: str
    filed: date
    fiscal_year: int | None
    fiscal_period: str | None


class FilingsProvider(Protocol):
    name: str

    def lookup(self, symbol: str) -> CompanyRef | None: ...

    def get_filings(self, cik: int) -> list[Filing]: ...

    def get_facts(self, cik: int) -> list[Fact]: ...


class CompanyNotFound(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "company_not_found"

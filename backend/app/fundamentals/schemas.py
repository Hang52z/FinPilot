from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

PeriodParam = Literal["annual", "quarterly"]


class ReportedValue(BaseModel):
    """A value traceable to its filing. `derived` values are computed from reported ones
    (a quarter from year-to-date totals, free cash flow, debt from its parts)."""

    value: Decimal
    concept: str
    accession: str
    derived: bool


class PeriodOut(BaseModel):
    fiscal_year: int
    fiscal_period: str | None
    start: date
    end: date
    filed: date
    form: str
    accession: str
    revenue: ReportedValue | None
    gross_profit: ReportedValue | None
    operating_income: ReportedValue | None
    net_income: ReportedValue | None
    eps_diluted: ReportedValue | None
    diluted_shares: ReportedValue | None
    operating_cash_flow: ReportedValue | None
    capital_expenditure: ReportedValue | None
    free_cash_flow: ReportedValue | None
    cash: ReportedValue | None
    long_term_debt: ReportedValue | None
    gross_margin: Decimal | None
    operating_margin: Decimal | None
    revenue_growth: Decimal | None
    earnings_growth: Decimal | None


class ValuationOut(BaseModel):
    price: Decimal | None
    price_date: date | None
    shares_outstanding: ReportedValue | None
    shares_date: date | None
    market_cap: Decimal | None
    ttm_end: date | None
    ttm_net_income: Decimal | None
    ttm_free_cash_flow: Decimal | None
    pe: Decimal | None
    price_to_fcf: Decimal | None


class FundamentalsOut(BaseModel):
    symbol: str
    cik: int
    name: str
    currency: Literal["USD"]
    period: PeriodParam
    periods: list[PeriodOut]
    valuation: ValuationOut
    source: str
    fetched_at: datetime | None


class FilingOut(BaseModel):
    accession: str
    form: str
    filed: date
    report_date: date | None
    accepted_at: datetime | None
    items: list[str]
    url: str


class FilingsOut(BaseModel):
    symbol: str
    cik: int
    filings: list[FilingOut]
    source: str
    fetched_at: datetime | None

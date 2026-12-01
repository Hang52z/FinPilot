from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, ValidationInfo, field_validator

from app.fundamentals.schemas import ReportedValue

# Allowed assumptions, in percent and years. The client shows these limits.
LIMITS: dict[str, tuple[Decimal, Decimal]] = {
    "growth": (Decimal(-50), Decimal(100)),
    "high_growth_years": (Decimal(1), Decimal(15)),
    "fade_years": (Decimal(0), Decimal(15)),
    "discount_rate": (Decimal(1), Decimal(30)),
    "terminal_growth": (Decimal(-5), Decimal(5)),
}
DEFAULT_DISCOUNT_RATE = Decimal(9)
DEFAULT_TERMINAL_GROWTH = Decimal("2.5")
DEFAULT_HIGH_GROWTH_YEARS = 5
DEFAULT_FADE_YEARS = 5

Percent = Annotated[Decimal, Field(decimal_places=2)]


def _bounded(name: str) -> Any:
    low, high = LIMITS[name]
    return Field(default=None, ge=low, le=high)


class AssumptionsIn(BaseModel):
    """Query parameters. Each one left out takes its default."""

    growth: Percent | None = _bounded("growth")
    high_growth_years: int | None = _bounded("high_growth_years")
    fade_years: int | None = _bounded("fade_years")
    discount_rate: Percent | None = _bounded("discount_rate")
    # Validated even when left out, against the given or default discount rate.
    terminal_growth: Percent | None = Field(
        default=None,
        ge=LIMITS["terminal_growth"][0],
        le=LIMITS["terminal_growth"][1],
        validate_default=True,
    )

    @field_validator("terminal_growth")
    @classmethod
    def _below_discount_rate(cls, value: Decimal | None, info: ValidationInfo) -> Decimal | None:
        if "discount_rate" not in info.data:
            return value  # the discount rate itself is invalid and reported
        rate = info.data["discount_rate"]
        rate = DEFAULT_DISCOUNT_RATE if rate is None else rate
        terminal = DEFAULT_TERMINAL_GROWTH if value is None else value
        if terminal >= rate:
            raise ValueError("terminal_growth must be below discount_rate")
        return value


class AssumptionsOut(BaseModel):
    growth: Decimal  # percent per year during the high-growth years
    high_growth_years: int
    fade_years: int
    discount_rate: Decimal  # percent
    terminal_growth: Decimal  # percent


class Bounds(BaseModel):
    min: Decimal
    max: Decimal


class SharesOut(BaseModel):
    reported: ReportedValue
    date: date
    split_adjusted: Decimal  # count on the price date, after splits since `date`


class BaseCashFlowOut(BaseModel):
    value: Decimal
    basis: Literal["ttm", "annual"]
    end: date


class NetCashOut(BaseModel):
    """Cash minus long-term debt on `end`. A part the filings do not report is null and left out."""

    value: Decimal
    end: date
    cash: ReportedValue | None
    debt: ReportedValue | None


class ProjectionYearOut(BaseModel):
    year: int
    growth: Decimal
    cash_flow: Decimal
    present_value: Decimal


class DcfOut(BaseModel):
    per_share: Decimal
    upside: Decimal | None  # percent versus the price
    enterprise_value: Decimal
    equity_value: Decimal
    terminal_value: Decimal
    terminal_present_value: Decimal
    years: list[ProjectionYearOut]


class ScenarioOut(BaseModel):
    name: Literal["bear", "base", "bull"]
    growth: Decimal
    per_share: Decimal
    upside: Decimal | None


class SensitivityOut(BaseModel):
    discount_rates: list[Decimal]  # columns
    terminal_growths: list[Decimal]  # rows
    per_share: list[list[Decimal | None]]


class ReverseDcfOut(BaseModel):
    implied_growth: Decimal | None
    revenue_cagr_3y: Decimal | None
    revenue_cagr_5y: Decimal | None
    fcf_cagr_3y: Decimal | None


class MultipleOut(BaseModel):
    current: Decimal | None  # trailing twelve months
    median: Decimal | None  # over the fiscal years in `years`
    low: Decimal | None
    high: Decimal | None
    implied_per_share: Decimal | None  # at the historical median


class YearMultipleOut(BaseModel):
    fiscal_year: int
    end: date
    price: Decimal | None
    market_cap: Decimal | None
    pe: Decimal | None
    price_to_fcf: Decimal | None


class RelativeOut(BaseModel):
    pe: MultipleOut
    price_to_fcf: MultipleOut
    years: list[YearMultipleOut]


Unavailable = Literal["no_shares", "no_cash_flow", "negative_cash_flow"]


class ValuationOut(BaseModel):
    symbol: str
    name: str
    currency: Literal["USD"]
    price: Decimal | None
    price_date: date | None
    shares: SharesOut | None
    base_cash_flow: BaseCashFlowOut | None
    net_cash: NetCashOut | None
    assumptions: AssumptionsOut
    defaults: AssumptionsOut
    limits: dict[str, Bounds]
    dcf: DcfOut | None
    unavailable: Unavailable | None  # why `dcf` is null
    scenarios: list[ScenarioOut]
    sensitivity: SensitivityOut | None
    reverse_dcf: ReverseDcfOut
    relative: RelativeOut
    source: str
    fetched_at: datetime | None
    computed_at: datetime


class PeerOut(BaseModel):
    symbol: str
    name: str | None
    price: Decimal | None
    price_date: date | None
    market_cap: Decimal | None
    pe: Decimal | None
    price_to_fcf: Decimal | None
    error: str | None  # error code when this peer's data could not be loaded


class PeerSummaryOut(BaseModel):
    median: Decimal | None
    implied_per_share: Decimal | None  # the company's value at the peers' median


class PeersOut(BaseModel):
    symbol: str
    peers: list[PeerOut]
    pe: PeerSummaryOut
    price_to_fcf: PeerSummaryOut
    computed_at: datetime

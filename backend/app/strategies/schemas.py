from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field, field_validator

from app.strategies.backtest import Mode, StrategyName

PERIODS = (1, 3, 5, 10)  # years
STAGED_MONTHS = (6, 12, 24)


class StrategyQuery(BaseModel):
    years: int = 5
    mode: Mode = "staged"
    months: int = 12  # staged mode: months over which DCA buys
    monthly: Decimal = Field(default=Decimal(500), gt=0, le=100_000, decimal_places=2)
    fee: Decimal = Field(default=Decimal(3), ge=0, le=100, decimal_places=2)  # per trade
    slippage: Decimal = Field(default=Decimal("0.05"), ge=0, le=5, decimal_places=2)  # percent
    dip: Decimal = Field(default=Decimal(10), ge=1, le=90, decimal_places=1)  # percent

    @field_validator("years")
    @classmethod
    def _known_period(cls, value: int) -> int:
        if value not in PERIODS:
            raise ValueError(f"years must be one of {PERIODS}")
        return value

    @field_validator("months")
    @classmethod
    def _known_months(cls, value: int) -> int:
        if value not in STAGED_MONTHS:
            raise ValueError(f"months must be one of {STAGED_MONTHS}")
        return value


class StrategyOut(BaseModel):
    """Money in the security's currency; returns and risk in percent."""

    strategy: StrategyName
    final_value: Decimal
    contributed: Decimal  # money deposited
    invested: Decimal  # cash spent on shares, including costs
    trades: int
    costs: Decimal  # fees plus slippage
    total_return: Decimal  # of the money deposited
    annual_return: Decimal  # money-weighted (IRR); CAGR when all money is there from the start
    max_drawdown: Decimal  # time-weighted
    sharpe: Decimal | None  # annualised, zero risk-free rate; null when the value never changes
    sortino: Decimal | None  # null without a losing day
    cvar: Decimal  # mean daily loss on the worst 5% of days


class StrategiesOut(BaseModel):
    symbol: str
    currency: str
    years: int
    mode: Mode
    months: int  # DCA purchases: over `months` (staged) or one per month of the period
    monthly: Decimal | None  # monthly mode: the amount deposited each month
    contributed: Decimal  # total money each strategy receives
    tranche: Decimal | None  # percent of the capital per dip buy; null when monthly
    fee: Decimal
    slippage: Decimal
    dip: Decimal
    data_from: date  # first close used
    data_as_of: date  # last close used
    strategies: list[StrategyOut]
    source: str

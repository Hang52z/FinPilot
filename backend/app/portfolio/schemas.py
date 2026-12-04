from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import BaseModel, Field, model_validator

from app.portfolio.ledger import Kind
from app.portfolio.scenario import Limit, StrategyName

TRADES = ("buy", "sell")
MAX_STEPS = 5

Currency = Annotated[str, Field(pattern=r"^[A-Z]{3}$")]
Positive = Annotated[Decimal, Field(gt=0, lt=Decimal("1e12"))]
Amount = Annotated[Decimal, Field(gt=0, lt=Decimal("1e12"), decimal_places=2)]
Rate = Annotated[Decimal, Field(gt=0, lt=Decimal("1e6"), decimal_places=8)]


# Transactions -------------------------------------------------------------------------------


class TransactionFields(BaseModel):
    """Trades: symbol, quantity, price, fee in the security's currency, and `fx_rate` (base
    currency per unit of that currency) when it is not the base currency. Deposits and withdrawals:
    `amount` in the base currency."""

    kind: Kind
    trade_date: date
    symbol: str | None = Field(default=None, max_length=10)
    quantity: Annotated[Decimal, Field(gt=0, lt=Decimal("1e12"), decimal_places=8)] | None = None
    price: Annotated[Decimal, Field(gt=0, lt=Decimal("1e9"), decimal_places=6)] | None = None
    fee: Annotated[Decimal, Field(ge=0, lt=Decimal("1e9"), decimal_places=2)] = Decimal(0)
    amount: Amount | None = None
    fx_rate: Rate | None = None

    @model_validator(mode="after")
    def _fields_for_kind(self) -> Self:
        if self.kind in TRADES:
            if self.symbol is None or self.quantity is None or self.price is None:
                raise ValueError("a trade needs symbol, quantity and price")
            if self.amount is not None:
                raise ValueError("amount is for deposits and withdrawals")
        else:
            if self.amount is None:
                raise ValueError("a deposit or withdrawal needs amount")
            if self.symbol or self.quantity or self.price or self.fee or self.fx_rate:
                raise ValueError("a deposit or withdrawal has only amount and trade_date")
        return self


class TransactionIn(TransactionFields):
    # Chosen by the client once per new transaction: retrying the request records it once.
    request_id: str = Field(pattern=r"^[A-Za-z0-9_-]{8,64}$")


class TransactionOut(BaseModel):
    id: int
    kind: Kind
    trade_date: date
    symbol: str | None
    quantity: Decimal | None
    price: Decimal | None
    fee: Decimal | None
    amount: Decimal | None
    currency: str  # of quantity * price and fee; the base currency for cash
    fx_rate: Decimal  # base currency per unit of `currency`
    cash_change: Decimal  # effect on cash, base currency
    created_at: datetime
    updated_at: datetime


class TransactionsOut(BaseModel):
    base_currency: str
    transactions: list[TransactionOut]  # newest first


# Portfolio ----------------------------------------------------------------------------------


class PortfolioUpdate(BaseModel):
    base_currency: Currency


class FxRateIn(BaseModel):
    rate: Rate  # base currency per unit of the currency
    as_of: date


class FxRateOut(BaseModel):
    currency: str
    rate: Decimal
    as_of: date
    entered_at: datetime


class HoldingOut(BaseModel):
    """Trade-currency amounts (`currency`) and base-currency amounts (`*_base`). Base amounts of
    value and gain are null without a current exchange rate for `currency`."""

    symbol: str
    name: str
    currency: str
    quantity: Decimal  # after splits
    average_cost: Decimal  # per share, fees included
    cost: Decimal
    cost_base: Decimal  # at the purchase rates
    price: Decimal | None  # last daily close; null when no price is stored
    price_date: date | None
    value: Decimal | None
    value_base: Decimal | None
    gain: Decimal | None  # unrealised
    gain_pct: Decimal | None
    gain_base: Decimal | None  # includes exchange-rate gains
    weight: Decimal | None  # percent of the total value


class TotalsOut(BaseModel):
    """Base currency. Values are null when a holding has no price or exchange rate."""

    holdings_value: Decimal | None
    cash: Decimal  # negative when purchases exceed recorded deposits
    cash_weight: Decimal | None  # percent of the total value
    total_value: Decimal | None
    cost: Decimal  # of the holdings
    gain: Decimal | None  # unrealised
    gain_pct: Decimal | None
    realized: Decimal  # from sales, closed positions included
    deposited: Decimal  # net of withdrawals


class RiskOut(BaseModel):
    """Today's holdings and weights over the past year of adjusted closes; percent."""

    observations: int
    data_from: date
    data_as_of: date
    volatility: Decimal  # annualised
    max_drawdown: Decimal
    var: Decimal  # one-day, 95%
    var_amount: Decimal  # base currency, at today's total value
    cvar: Decimal


class ConcentrationOut(BaseModel):
    largest: Decimal  # percent of the total value
    largest_symbol: str
    effective_holdings: Decimal


RiskUnavailable = Literal["prices_missing", "fx_rate_missing", "insufficient_history", "no_value"]


class PortfolioOut(BaseModel):
    base_currency: str
    transactions: int  # count; the base currency can change only while it is 0
    holdings: list[HoldingOut]  # open positions, largest value first
    totals: TotalsOut
    fx_rates: list[FxRateOut]
    fx_missing: list[str]  # currencies of holdings without a current rate
    risk: RiskOut | None
    risk_unavailable: RiskUnavailable | None  # why `risk` is null while there are holdings
    concentration: ConcentrationOut | None
    prices_as_of: date | None  # latest close used
    source: str


# Scenario -----------------------------------------------------------------------------------


class StepIn(BaseModel):
    price: Positive
    amount: Amount


class ScenarioIn(BaseModel):
    """One currency throughout: the stock's."""

    price: Positive  # today's price
    budget: Amount  # base of the exposure limit
    shares: Annotated[Decimal, Field(ge=0, lt=Decimal("1e12"))] = Decimal(0)
    average_cost: Annotated[Decimal, Field(ge=0, lt=Decimal("1e9"))] = Decimal(0)
    cash: Annotated[Decimal, Field(ge=0, lt=Decimal("1e12"), decimal_places=2)]
    steps: list[StepIn] = Field(min_length=1, max_length=MAX_STEPS)
    max_exposure: Annotated[Decimal, Field(gt=0, le=100, decimal_places=2)] = Decimal(100)
    min_cash: Annotated[Decimal, Field(ge=0, lt=Decimal("1e12"), decimal_places=2)] = Decimal(0)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        prices = [s.price for s in self.steps]
        if any(p >= self.price for p in prices):
            raise ValueError("target prices must be below today's price")
        if len(set(prices)) != len(prices):
            raise ValueError("target prices must differ")
        if self.shares > 0 and self.average_cost == 0:
            raise ValueError("an initial position needs its average cost")
        return self


class StateOut(BaseModel):
    shares: Decimal
    average_cost: Decimal | None
    cash: Decimal


class StepOut(BaseModel):
    price: Decimal
    amount: Decimal  # planned
    invested: Decimal  # after the limits
    limited_by: Limit | None
    after: StateOut
    exposure: Decimal  # percent of the budget, at the step price


class OutcomeOut(BaseModel):
    shares: Decimal
    average_cost: Decimal | None
    cash: Decimal
    value: Decimal
    gain: Decimal  # negative: the potential loss at this price
    exposure: Decimal  # percent of the budget


class LevelOut(BaseModel):
    price: Decimal
    change: Decimal  # percent from today's price
    outcomes: dict[StrategyName, OutcomeOut]


class ScenarioOut(BaseModel):
    steps: list[StepOut]  # the plan, highest target first
    levels: list[LevelOut]  # today's price, each target, then half the lowest price

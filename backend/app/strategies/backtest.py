"""Benchmark investment strategies replayed on daily adjusted closes. Pure functions, no I/O.

Money arrives as deposits and each strategy spends it with buy orders; it decides each day
from closes up to that day and never sells. Adjusted closes reinvest dividends. Every buy pays a
fixed fee and slippage (a price worse than the close by a fraction). Fractional shares are allowed;
cash earns nothing; holdings are valued at the close, without selling costs.

Funding modes (all strategies in a comparison receive the same total):
- staged: CAPITAL on the first day; DCA buys equal amounts over the first `months` months.
- full: CAPITAL on the first day; DCA buys equal amounts in every month of the period.
- monthly: `amount` arrives on the first trading day of each month. DCA buys it on arrival; dip
  buying saves it and buys with all saved cash after a dip; buy and hold is a reference that gets
  the same total on the first day.

Dip buying buys after the close falls `dip` below the highest close since the last buy (or the
start): a TRANCHE of CAPITAL each time when the money is there from the start, all saved cash when
it arrives monthly.

Measures: the annual return is money-weighted (the IRR of the deposits and the final value; equal to
CAGR when everything is deposited on the first day). Drawdown, Sharpe, Sortino and CVaR use daily
time-weighted returns, which deposits do not move. Sharpe and Sortino use a zero risk-free rate.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal

import numpy as np

from app.forecast.returns import TRADING_DAYS, Floats

Mode = Literal["staged", "full", "monthly"]
StrategyName = Literal["buy_and_hold", "dca", "dip_buying"]

CAPITAL = 10_000.0  # in the price currency, for the staged and full modes
TRANCHE = 0.20  # of CAPITAL, per dip buy
TAIL = 0.05  # CVaR of the worst 5% of days

Flow = tuple[int, float]  # (day index, amount): a deposit, or cash to spend on a buy


@dataclass(frozen=True)
class Costs:
    fee: float  # per trade, in the price currency
    slippage: float  # fraction of the price, e.g. 0.0005


@dataclass(frozen=True)
class Strategy:
    deposits: list[Flow]
    orders: list[Flow]


@dataclass(frozen=True)
class Outcome:
    final_value: float
    contributed: float  # deposits
    invested: float  # cash spent on shares, including costs
    trades: int
    costs: float  # fees plus slippage
    total_return: float  # of the deposits
    annual_return: float  # money-weighted (IRR)
    max_drawdown: float  # deepest fall of the time-weighted value, positive fraction
    sharpe: float | None  # annualised; None when the value never changes
    sortino: float | None  # None without a losing day
    cvar: float  # mean daily loss on the worst 5% of days, positive fraction


def month_starts(dates: Sequence[date], months: int) -> list[int]:
    """First trading day of each month, starting with the first day; at most `months` of them."""
    firsts = [0] + [
        i
        for i in range(1, len(dates))
        if (dates[i].year, dates[i].month) != (dates[i - 1].year, dates[i - 1].month)
    ]
    return firsts[:months]


def dips(closes: Floats, dip: float, limit: int | None) -> list[int]:
    """Days the close is `dip` below the highest close since the last such day (or the start)."""
    days: list[int] = []
    high = float(closes[0])
    for i, close in enumerate(closes.tolist()):
        if limit is not None and len(days) >= limit:
            break
        high = max(high, close)
        if close <= high * (1 - dip):
            days.append(i)
            high = close
    return days


def plan(
    mode: Mode, closes: Floats, dates: Sequence[date], months: int, amount: float, dip: float
) -> dict[StrategyName, Strategy]:
    """Deposits and orders of each strategy. `months` is the DCA length (staged) or the period."""
    if mode == "monthly":
        firsts = month_starts(dates, months)
        monthly = [(i, amount) for i in firsts]
        total = amount * len(firsts)
        return {
            "buy_and_hold": Strategy([(0, total)], [(0, total)]),
            "dca": Strategy(monthly, monthly),
            "dip_buying": Strategy(monthly, [(i, math.inf) for i in dips(closes, dip, None)]),
        }
    firsts = month_starts(dates, months)
    start = [(0, CAPITAL)]
    return {
        "buy_and_hold": Strategy(start, start),
        "dca": Strategy(start, [(i, CAPITAL / months) for i in firsts]),
        "dip_buying": Strategy(
            start, [(i, CAPITAL * TRANCHE) for i in dips(closes, dip, round(1 / TRANCHE))]
        ),
    }


def replay(closes: Floats, dates: Sequence[date], strategy: Strategy, costs: Costs) -> Outcome:
    """Deposits arrive before the day's buy; each buy is capped at the cash there is."""
    deposits = np.zeros(len(closes))
    for i, amount in strategy.deposits:
        deposits[i] += amount
    by_day = dict(strategy.orders)
    cash, shares, invested, paid, trades = 0.0, 0.0, 0.0, 0.0, 0
    values = np.empty(len(closes))
    for i, close in enumerate(closes.tolist()):
        cash += float(deposits[i])
        spend = min(by_day.get(i, 0.0), cash)
        if spend > costs.fee:
            price = close * (1 + costs.slippage)
            bought = (spend - costs.fee) / price
            shares += bought
            cash -= spend
            invested += spend
            paid += costs.fee + bought * (price - close)
            trades += 1
        values[i] = cash + shares * close
    return measure(values, deposits, dates, invested, trades, paid)


def irr(deposits: Floats, dates: Sequence[date], final: float) -> float:
    """Annual rate at which the deposits grow to `final` by the last day (bisection)."""
    years = np.array([(dates[-1] - d).days / 365.25 for d in dates])
    if years[0] <= 0:
        return 0.0

    def excess(rate: float) -> float:
        return float(np.sum(deposits * (1 + rate) ** years)) - final

    low, high = -0.9999, 1.0
    while excess(high) < 0:
        high *= 2
    for _ in range(200):
        mid = (low + high) / 2
        low, high = (mid, high) if excess(mid) < 0 else (low, mid)
    return (low + high) / 2


def measure(
    values: Floats,
    deposits: Floats,
    dates: Sequence[date],
    invested: float,
    trades: int,
    costs: float,
) -> Outcome:
    before = values[:-1]
    held = before > 0
    daily = ((values[1:] - deposits[1:])[held] / before[held]) - 1
    index = np.concatenate(([1.0], np.cumprod(1 + daily)))
    contributed = float(deposits.sum())
    final = float(values[-1])
    sd = float(daily.std(ddof=1)) if daily.size > 1 else 0.0
    downside = math.sqrt(float(np.mean(np.minimum(daily, 0) ** 2))) if daily.size else 0.0
    mean = float(daily.mean()) if daily.size else 0.0
    worst = np.sort(daily)[: max(1, math.ceil(daily.size * TAIL))] if daily.size else np.zeros(1)
    return Outcome(
        final_value=final,
        contributed=contributed,
        invested=invested,
        trades=trades,
        costs=costs,
        total_return=final / contributed - 1,
        annual_return=irr(deposits, dates, final),
        max_drawdown=float(np.max(1 - index / np.maximum.accumulate(index))),
        sharpe=mean / sd * math.sqrt(TRADING_DAYS) if sd > 0 else None,
        sortino=mean / downside * math.sqrt(TRADING_DAYS) if downside > 0 else None,
        cvar=max(0.0, -float(worst.mean())),
    )

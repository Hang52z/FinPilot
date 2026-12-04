"""Risk of the current holdings, replayed on past closes. Pure functions over NumPy arrays.

The question answered is "how much would today's portfolio have moved": today's weights are held
constant over the window, cash earns nothing and does not move. Exchange-rate changes are not
included (no exchange-rate history is stored).
"""

from dataclasses import dataclass

import numpy as np

from app.forecast.returns import TRADING_DAYS, Floats, drawdowns

MIN_OBSERVATIONS = 60  # about three months of common trading days
TAIL = 0.05  # value at risk and CVaR on the worst 5% of days


@dataclass(frozen=True)
class Risk:
    observations: int
    volatility: float  # annualised standard deviation of daily returns
    max_drawdown: float  # positive fraction
    var: float  # one-day loss exceeded on 5% of days, positive fraction
    cvar: float  # mean one-day loss on those days


@dataclass(frozen=True)
class Concentration:
    largest: float  # weight of the largest holding in the total value
    effective_holdings: float  # 1 / sum of squared holding weights: n for n equal holdings


def portfolio_risk(closes: Floats, weights: Floats) -> Risk | None:
    """`closes` has one column per holding on common dates (adjusted, oldest first); `weights` are
    each holding's share of the total value, cash being the rest. None with too few closes."""
    if closes.shape[0] - 1 < MIN_OBSERVATIONS:
        return None
    returns = closes[1:] / closes[:-1] - 1
    daily: Floats = returns @ weights
    wealth = np.concatenate(([1.0], np.cumprod(1 + daily)))
    tail = np.sort(daily)[: max(1, int(np.ceil(TAIL * daily.size)))]
    return Risk(
        observations=int(daily.size),
        volatility=float(daily.std(ddof=1) * np.sqrt(TRADING_DAYS)),
        max_drawdown=float(drawdowns(wealth).max()),
        var=float(max(0.0, -np.quantile(daily, TAIL))),
        cvar=float(max(0.0, -tail.mean())),
    )


def concentration(holding_weights: Floats) -> Concentration | None:
    """Weights of the holdings in the total value (cash excluded from the effective count)."""
    total = float(holding_weights.sum())
    if holding_weights.size == 0 or total <= 0:
        return None
    shares = holding_weights / total
    return Concentration(
        largest=float(holding_weights.max()),
        effective_holdings=float(1 / np.sum(shares**2)),
    )

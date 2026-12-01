"""Statistics of daily adjusted closes. Pure functions over NumPy arrays, no I/O.

Returns are daily log returns of adjusted closes, so splits and dividends do not create jumps.
"""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

TRADING_DAYS = 252
ROLLING_WINDOWS = (21, 63)  # about one and three months
OUTLIER_Z = 5.0  # daily returns this many standard deviations from the mean are flagged
GAP_DAYS = 7  # calendar days between closes that indicate missing data

Floats = NDArray[np.float64]


@dataclass(frozen=True)
class Statistics:
    observations: int
    mean: float  # daily log return
    volatility: float  # daily standard deviation of log returns
    annual_volatility: float
    rolling_volatility: dict[int, float]  # window (days) → latest annualised volatility
    skewness: float
    excess_kurtosis: float  # 0 for a normal distribution
    max_drawdown: float  # deepest fall from a running peak, as a positive fraction
    current_drawdown: float
    outliers: int
    gaps: int


def log_returns(closes: Floats) -> Floats:
    if closes.size < 2 or np.any(closes <= 0):
        raise ValueError("need at least two positive closes")
    return np.diff(np.log(closes))


def rolling_volatility(returns: Floats, window: int) -> Floats:
    """Annualised standard deviation over each trailing `window` of returns."""
    if returns.size < window:
        return np.empty(0)
    windows = np.lib.stride_tricks.sliding_window_view(returns, window)
    out: Floats = windows.std(axis=1, ddof=1) * np.sqrt(TRADING_DAYS)
    return out


def drawdowns(closes: Floats) -> Floats:
    """Fall from the running peak at each close, as positive fractions."""
    peaks = np.maximum.accumulate(closes)
    return 1 - closes / peaks


def statistics(closes: Floats, gaps: int = 0) -> Statistics:
    """`gaps` counts calendar gaps in the dates, which this function does not see."""
    r = log_returns(closes)
    mean, sd = float(r.mean()), float(r.std(ddof=1))
    z = (r - mean) / sd if sd > 0 else np.zeros_like(r)
    dd = drawdowns(closes)
    return Statistics(
        observations=int(r.size),
        mean=mean,
        volatility=sd,
        annual_volatility=sd * float(np.sqrt(TRADING_DAYS)),
        rolling_volatility={
            w: float(v[-1]) for w in ROLLING_WINDOWS if (v := rolling_volatility(r, w)).size
        },
        skewness=float(np.mean(z**3)),
        excess_kurtosis=float(np.mean(z**4) - 3),
        max_drawdown=float(dd.max()),
        current_drawdown=float(dd[-1]),
        outliers=int(np.sum(np.abs(z) > OUTLIER_Z)),
        gaps=gaps,
    )

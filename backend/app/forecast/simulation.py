"""Monte Carlo simulation of future prices. Pure functions, no I/O.

Every model draws daily log returns; prices are the last close times exp(cumulative return).
The same model, parameters, seed and path count always produce the same paths.

Models:
- random_walk: normal returns with zero drift and historical volatility.
- gbm: normal returns with historical mean and volatility (geometric Brownian motion).
- bootstrap: historical daily returns resampled with replacement.
- garch: GARCH(1,1) with Student-t innovations; volatility changes from day to day.
"""

from collections.abc import Collection
from dataclasses import dataclass, field
from typing import Literal

import numpy as np

from app.forecast.garch import Garch
from app.forecast.returns import TRADING_DAYS, Floats

ModelName = Literal["random_walk", "bootstrap", "gbm", "garch"]
QUANTILES = (5, 25, 50, 75, 95)
DOWNSIDE = 0.10  # downside probability: ending at least this far below the last close
TAIL = 5  # VaR and CVaR at the 95% level: the worst 5% of outcomes


@dataclass(frozen=True)
class Spec:
    """A fitted model, ready to simulate."""

    model: ModelName
    mu: float  # daily mean log return (zero for the random walk)
    sigma: float  # daily volatility
    history: Floats | None = None  # bootstrap sample
    garch: Garch | None = None


@dataclass(frozen=True)
class Paths:
    """Per-path results; prices are relative to the last close, in log terms."""

    terminal: Floats  # log(P_T / P_0)
    low: Floats  # lowest log price relative to P_0 along the path (at most 0)
    high: Floats  # highest (at least 0)
    max_drawdown: Floats  # deepest log fall from a running peak
    bands: Floats  # (horizon, len(QUANTILES)) quantiles of log price for each day
    kept: dict[int, Floats] = field(default_factory=dict)  # day → log price on that day


@dataclass(frozen=True)
class Summary:
    terminal: dict[int, float]  # quantile → price on the last day
    bands: list[dict[int, float]]  # quantile → price, for each day 1..horizon
    expected_return: float  # mean simple return over the horizon
    volatility: float  # annualised, from the spread of simulated returns
    probability_of_loss: float  # ending below the last close
    downside_probability: float  # ending DOWNSIDE or more below it
    var: float  # 95% value at risk: loss not exceeded in 95% of outcomes
    cvar: float  # 95% conditional VaR: mean loss in the worst 5%
    max_drawdown: dict[int, float]  # 50 and 95 → drawdown fraction


def simulate(spec: Spec, horizon: int, paths: int, seed: int, keep: Collection[int] = ()) -> Paths:
    """Simulates `paths` paths of `horizon` trading days, one day at a time to bound memory.

    `keep` names days (1..horizon) whose per-path log prices are returned in `Paths.kept`;
    backtests score several horizons from one simulation.
    """
    rng = np.random.default_rng(seed)
    kept: dict[int, Floats] = {}
    log_price = np.zeros(paths)
    low, high, peak, max_dd = (np.zeros(paths) for _ in range(4))
    bands = np.empty((horizon, len(QUANTILES)))
    variance = np.full(paths, spec.garch.last_variance) if spec.garch else None

    for day in range(horizon):
        if spec.model == "bootstrap":
            assert spec.history is not None
            r = rng.choice(spec.history, size=paths)
        elif spec.model == "garch":
            g = spec.garch
            assert g is not None and variance is not None
            z = rng.standard_t(g.nu, size=paths) * np.sqrt((g.nu - 2) / g.nu)
            shock = np.sqrt(variance) * z
            r = g.mu + shock
            variance = g.omega + g.alpha * shock**2 + g.beta * variance
        else:
            r = spec.mu + spec.sigma * rng.standard_normal(paths)
        log_price += r
        np.minimum(low, log_price, out=low)
        np.maximum(high, log_price, out=high)
        np.maximum(peak, log_price, out=peak)
        np.maximum(max_dd, peak - log_price, out=max_dd)
        bands[day] = np.percentile(log_price, QUANTILES)
        if day + 1 in keep:
            kept[day + 1] = log_price.copy()
    return Paths(log_price, low, high, max_dd, bands, kept)


def summarize(p: Paths, price: float) -> Summary:
    returns = np.expm1(p.terminal)
    worst = np.percentile(returns, TAIL)
    horizon = p.bands.shape[0]
    drawdowns = -np.expm1(-p.max_drawdown)
    return Summary(
        terminal={q: price * float(np.exp(v)) for q, v in zip(QUANTILES, p.bands[-1], strict=True)},
        bands=[
            {q: price * float(np.exp(v)) for q, v in zip(QUANTILES, day, strict=True)}
            for day in p.bands
        ],
        expected_return=float(returns.mean()),
        volatility=float(p.terminal.std(ddof=1) * np.sqrt(TRADING_DAYS / horizon)),
        probability_of_loss=float(np.mean(returns < 0)),
        downside_probability=float(np.mean(returns <= -DOWNSIDE)),
        var=float(-worst),
        cvar=float(-returns[returns <= worst].mean()),
        max_drawdown={q: float(np.percentile(drawdowns, q)) for q in (50, 95)},
    )


def target_probabilities(p: Paths, price: float, target: float) -> tuple[float, float]:
    """For a target above the last close: P(ending at or above it), P(reaching it at any time).

    Below the last close, the same for ending at or below it and falling to it. The second is
    never smaller than the first: a path that ends beyond the target has reached it.
    """
    level = float(np.log(target / price))
    if target >= price:
        return float(np.mean(p.terminal >= level)), float(np.mean(p.high >= level))
    return float(np.mean(p.terminal <= level)), float(np.mean(p.low <= level))

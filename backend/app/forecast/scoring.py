"""Scoring forecasts against what happened. Pure functions, no I/O.

A forecast is a sample of simulated log returns over a horizon; the outcome is the realised log
return. Scores are on simple returns in percent, so errors read as "percentage points of return".

- MAE / RMSE: error of the median forecast.
- Brier score: of the probability of loss (ending below the starting price).
- CRPS: continuous ranked probability score of the whole distribution (lower is better); equals
  the absolute error when the forecast is a single value.
- Coverage: share of outcomes inside the 25-75% and 5-95% ranges (nominal 50% and 90%).
- Directional accuracy: share of outcomes on the side of the median forecast; none for models
  without drift, which have no directional view.
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np

from app.forecast.returns import Floats
from app.forecast.simulation import ModelName

MODELS: tuple[ModelName, ...] = ("random_walk", "gbm", "bootstrap", "garch")  # simplest first
BASELINE: ModelName = "random_walk"
NO_DIRECTION: frozenset[ModelName] = frozenset({"random_walk"})
NOMINAL = 0.90  # coverage of the 5-95% range when the model is calibrated
MIN_EFFECTIVE = 10  # independent outcomes needed before a model can be called validated
Z = 2.0  # about 95% confidence for comparisons and calibration


@dataclass(frozen=True)
class Score:
    """One forecast against its outcome. Returns are simple, in percent."""

    origin: date  # the forecast's data cut-off
    realised_on: date  # the close it is scored against
    realised: float
    p5: float
    p25: float
    p50: float
    p75: float
    p95: float
    p_loss: float  # forecast probability of ending below the starting price, 0..1
    crps: float


@dataclass(frozen=True)
class Metrics:
    count: int
    mae: float
    rmse: float
    brier: float
    crps: float
    coverage_50: float  # 0..1
    coverage_90: float
    directional_accuracy: float | None


def crps(samples: Floats, outcome: float) -> float:
    """Sample CRPS: E|X - y| - ½·E|X - X'|, the second term from the sorted sample in O(n log n)."""
    x = np.sort(samples)
    n = x.size
    i = np.arange(1, n + 1)
    spread = float(np.sum((2 * i - n - 1) * x)) / n**2
    return float(np.mean(np.abs(x - outcome))) - spread


def score(origin: date, realised_on: date, samples: Floats, realised: float) -> Score:
    """Scores simulated log returns `samples` against the realised log return."""
    x = np.expm1(samples) * 100
    y = math.expm1(realised) * 100
    p5, p25, p50, p75, p95 = (float(v) for v in np.percentile(x, (5, 25, 50, 75, 95)))
    return Score(
        origin=origin,
        realised_on=realised_on,
        realised=y,
        p5=p5,
        p25=p25,
        p50=p50,
        p75=p75,
        p95=p95,
        p_loss=float(np.mean(x < 0)),
        crps=crps(x, y),
    )


def metrics(scores: Sequence[Score], directional: bool) -> Metrics | None:
    if not scores:
        return None
    y = np.array([s.realised for s in scores])
    median = np.array([s.p50 for s in scores])
    err = median - y
    loss = (y < 0).astype(float)
    p_loss = np.array([s.p_loss for s in scores])
    return Metrics(
        count=len(scores),
        mae=float(np.mean(np.abs(err))),
        rmse=float(np.sqrt(np.mean(err**2))),
        brier=float(np.mean((p_loss - loss) ** 2)),
        crps=float(np.mean([s.crps for s in scores])),
        coverage_50=float(np.mean([s.p25 <= s.realised <= s.p75 for s in scores])),
        coverage_90=float(np.mean([s.p5 <= s.realised <= s.p95 for s in scores])),
        directional_accuracy=(float(np.mean((median > 0) == (y > 0))) if directional else None),
    )


def effective(count: int, horizon: int, step: int) -> float:
    """Independent outcomes among `count` forecasts made every `step` days for `horizon` days.

    Forecasts whose horizons overlap share outcomes, so they count as a fraction of one.
    """
    return count * min(1.0, step / horizon)


def better(candidate: Sequence[Score], incumbent: Sequence[Score], horizon: int, step: int) -> bool:
    """Whether `candidate` has a lower CRPS than `incumbent` beyond chance (paired by origin)."""
    by_origin = {s.origin: s.crps for s in incumbent}
    d = np.array([by_origin[s.origin] - s.crps for s in candidate if s.origin in by_origin])
    n = effective(d.size, horizon, step)
    if n < 2:
        return False
    se = float(d.std(ddof=1)) / math.sqrt(n)
    return float(d.mean()) > Z * se


def select(by_model: Mapping[ModelName, Sequence[Score]], horizon: int, step: int) -> ModelName:
    """The simplest model that no more complex model beats by more than chance."""
    chosen = MODELS[0]
    for model in MODELS[1:]:
        if better(by_model[model], by_model[chosen], horizon, step):
            chosen = model
    return chosen


def validated(scores: Sequence[Score], baseline: Sequence[Score], horizon: int, step: int) -> bool:
    """Enough independent outcomes, a calibrated 90% range and a CRPS no worse than the baseline."""
    m, b = metrics(scores, False), metrics(baseline, False)
    n = effective(len(scores), horizon, step)
    if m is None or b is None or n < MIN_EFFECTIVE:
        return False
    tolerance = Z * math.sqrt(NOMINAL * (1 - NOMINAL) / n)
    return abs(m.coverage_90 - NOMINAL) <= tolerance and m.crps <= b.crps

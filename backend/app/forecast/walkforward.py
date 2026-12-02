"""Walk-forward (rolling-origin) backtest of the forecast models. Pure, no I/O.

Every STEP trading days over the last YEARS years, each model is fitted to the closes up to that
day only (the same five-year window the live forecast uses), simulated, and scored at every horizon
against the close that followed. Nothing after an origin is used to fit or simulate from it.

Origins are split in time: the first half is the validation period, used to select a model, and
the second half the test period, used to report results and decide whether a model is validated.
Validation forecasts whose outcome falls after the first test origin are dropped, so the test
period never informs the selection.

All models share each origin's seed (common random numbers), so differences between them are
differences between the models, not between random draws.
"""

from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np

from app.forecast.fitting import MIN_RETURNS, WINDOW, fit_model, model_spec
from app.forecast.returns import Floats, log_returns
from app.forecast.scoring import (
    BASELINE,
    MODELS,
    NO_DIRECTION,
    Metrics,
    Score,
    metrics,
    score,
    select,
    validated,
)
from app.forecast.simulation import ModelName, simulate

STEP = 21  # trading days between origins: about a month
PATHS = 2_000  # per forecast; enough for stable quantiles and CRPS
YEARS = 10  # origins within this many years before the last close


class TooShort(ValueError):
    """Fewer than two origins: not enough history to backtest."""


@dataclass(frozen=True)
class WalkForward:
    origins: list[date]
    split: date  # the first test origin
    scores: dict[ModelName, dict[int, list[Score]]]  # model → horizon → one score per origin
    fallbacks: int  # GARCH fits that fell back to GBM


@dataclass(frozen=True)
class ModelResult:
    validation: Metrics | None
    test: Metrics | None
    validated: bool


@dataclass(frozen=True)
class HorizonResult:
    selected: ModelName  # chosen on the validation period
    models: dict[ModelName, ModelResult]


def window_start(dates: Sequence[date], i: int) -> int:
    return bisect_right(dates, dates[i] - WINDOW)


def origins(dates: Sequence[date], horizons: Sequence[int]) -> list[int]:
    """Indices of the forecast origins: STEP apart, each with a full year of history behind it
    and at least the shortest horizon of closes after it."""
    first_day = dates[-1] - timedelta(days=round(YEARS * 365.25))
    shortest = min(horizons)
    eligible = [
        i
        for i in range(len(dates) - shortest)
        if dates[i] >= first_day and i - window_start(dates, i) + 1 > MIN_RETURNS
    ]
    return eligible[::STEP]


def walk_forward(
    dates: Sequence[date], closes: Floats, horizons: Sequence[int], seed: int
) -> WalkForward:
    idx = origins(dates, horizons)
    if len(idx) < 2:
        raise TooShort()
    scores: dict[ModelName, dict[int, list[Score]]] = {m: {h: [] for h in horizons} for m in MODELS}
    fallbacks = 0
    for i in idx:
        r = log_returns(closes[window_start(dates, i) : i + 1])
        due = [h for h in horizons if i + h < len(dates)]
        for model in MODELS:
            used, fallback, params = fit_model(model, r)
            fallbacks += fallback is not None
            paths = simulate(model_spec(used, params, r), max(due), PATHS, seed + i, keep=due)
            for h in due:
                realised = float(np.log(closes[i + h] / closes[i]))
                scores[model][h].append(score(dates[i], dates[i + h], paths.kept[h], realised))
    return WalkForward([dates[i] for i in idx], dates[idx[len(idx) // 2]], scores, fallbacks)


def periods(scores: Sequence[Score], split: date) -> tuple[list[Score], list[Score]]:
    """(validation, test): validation outcomes all known by the first test origin."""
    return (
        [s for s in scores if s.realised_on <= split],
        [s for s in scores if s.origin >= split],
    )


def evaluate(wf: WalkForward) -> dict[int, HorizonResult]:
    """Per horizon: the model selected on validation and each model's results in both periods."""
    out: dict[int, HorizonResult] = {}
    for h in next(iter(wf.scores.values())):
        split = {m: periods(wf.scores[m][h], wf.split) for m in MODELS}
        out[h] = HorizonResult(
            selected=select({m: v for m, (v, _) in split.items()}, h, STEP),
            models={
                m: ModelResult(
                    validation=metrics(v, m not in NO_DIRECTION),
                    test=metrics(t, m not in NO_DIRECTION),
                    validated=validated(t, split[BASELINE][1], h, STEP),
                )
                for m, (v, t) in split.items()
            },
        )
    return out

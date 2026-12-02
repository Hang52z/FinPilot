from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator

ModelParam = Literal["random_walk", "bootstrap", "gbm", "garch"]
HORIZONS = (7, 30, 90, 180)  # trading days
DEFAULT_PATHS = 10_000
MAX_PATHS = 100_000


class ForecastQuery(BaseModel):
    model: ModelParam = "garch"
    horizon: int = 30
    paths: int = Field(default=DEFAULT_PATHS, ge=1_000, le=MAX_PATHS, multiple_of=1_000)
    target: Decimal | None = Field(default=None, gt=0, decimal_places=4)

    @field_validator("horizon")
    @classmethod
    def _known_horizon(cls, value: int) -> int:
        if value not in HORIZONS:
            raise ValueError(f"horizon must be one of {HORIZONS}")
        return value


class Quantiles(BaseModel):
    """Price quantiles, e.g. `p5`: 5% of simulated prices are at or below it."""

    p5: Decimal
    p25: Decimal
    p50: Decimal
    p75: Decimal
    p95: Decimal


class Band(Quantiles):
    day: int  # trading days after `data_as_of`


class DrawdownOut(BaseModel):
    p50: Decimal  # percent
    p95: Decimal


class StatisticsOut(BaseModel):
    """Daily log returns of adjusted closes over the data window. Percent unless noted."""

    observations: int
    mean_daily_return: Decimal
    annual_volatility: Decimal
    rolling_volatility_21d: Decimal | None
    rolling_volatility_63d: Decimal | None
    skewness: Decimal  # unitless
    excess_kurtosis: Decimal  # unitless; 0 for a normal distribution
    max_drawdown: Decimal
    current_drawdown: Decimal
    outliers: int  # returns more than 5 standard deviations from the mean
    gaps: int  # more than 7 calendar days between closes


class TargetOut(BaseModel):
    price: Decimal
    end_probability: Decimal  # percent: ending at or beyond the target on the last day
    touch_probability: Decimal  # percent: reaching it on any day of the horizon


class ForecastOut(BaseModel):
    symbol: str
    model: ModelParam  # requested
    used_model: ModelParam  # differs from `model` after a fallback
    fallback: str | None  # why: `garch_fit_failed`
    horizon: int
    paths: int
    seed: int
    price: Decimal  # last close, the starting point
    data_from: date
    data_as_of: date  # data cut-off: the last close used
    statistics: StatisticsOut
    parameters: dict[str, float]  # fitted daily parameters, full precision
    quantiles: Quantiles  # price on the last day
    bands: list[Band]  # for each trading day of the horizon
    expected_return: Decimal  # percent, mean over all paths
    volatility: Decimal  # percent, annualised
    probability_of_loss: Decimal  # percent: ending below `price`
    downside_probability: Decimal  # percent: ending 10% or more below `price`
    var: Decimal  # percent: 95% value at risk over the horizon (a loss, positive)
    cvar: Decimal  # percent: mean loss in the worst 5% of outcomes
    max_drawdown: DrawdownOut
    target: TargetOut | None
    validated: bool  # the latest backtest validated this model at this horizon
    source: str  # price data source
    created_at: datetime  # when this run was generated


class MetricsOut(BaseModel):
    """Forecasts scored against outcomes. Errors in percentage points of return."""

    count: int
    mae: Decimal  # median forecast vs outcome
    rmse: Decimal
    crps: Decimal  # whole distribution; lower is better
    brier: Decimal  # probability of loss, 0 (perfect) to 1
    coverage_50: Decimal  # percent of outcomes inside the 25-75% range
    coverage_90: Decimal  # percent inside the 5-95% range
    directional_accuracy: Decimal | None  # percent; null for models without drift


class ModelBacktestOut(BaseModel):
    model: ModelParam
    validation: MetricsOut | None
    test: MetricsOut | None
    validated: bool  # test period: calibrated 90% range and CRPS no worse than the random walk


class HorizonBacktestOut(BaseModel):
    horizon: int
    selected: ModelParam  # on the validation period: simplest model not beaten beyond chance
    models: list[ModelBacktestOut]


class BacktestRunOut(BaseModel):
    version: str
    seed: int
    paths: int
    step: int  # trading days between origins
    data_from: date
    data_as_of: date
    first_origin: date
    split_on: date  # first test origin; earlier origins are the validation period
    last_origin: date
    origins: int
    fallbacks: int  # GARCH fits that fell back to GBM
    horizons: list[HorizonBacktestOut]
    started_at: datetime
    finished_at: datetime


class LiveOut(BaseModel):
    """Stored forecasts whose horizon has passed, scored against the actual close."""

    model: ModelParam
    horizon: int
    metrics: MetricsOut


class BacktestOut(BaseModel):
    symbol: str
    status: Literal["none", "running", "complete", "failed"]  # of the latest attempt
    run: BacktestRunOut | None  # the latest complete run
    current: bool  # `run` uses the latest stored close
    live: list[LiveOut]
    source: str

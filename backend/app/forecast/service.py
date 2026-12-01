"""Forecast use cases: fit a model to stored closes, simulate, store the run, answer from it.

A run is stored once per security, model, horizon, path count and data cut-off and never changed.
Asking again on the same data returns the stored run; a target price re-runs the stored
simulation (same parameters and seed, hence the same paths) to measure it.
"""

import logging
import secrets
from collections.abc import Callable
from datetime import date, datetime, timedelta
from decimal import Decimal
from itertools import pairwise
from typing import Any

import numpy as np
from fastapi import status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.forecast import returns as stats
from app.forecast.garch import FitError, Garch, fit
from app.forecast.models import Forecast
from app.forecast.schemas import (
    Band,
    DrawdownOut,
    ForecastOut,
    ForecastQuery,
    ModelParam,
    Quantiles,
    StatisticsOut,
    TargetOut,
)
from app.forecast.simulation import Paths, Spec, simulate, summarize, target_probabilities
from app.market.models import MarketPrice, Security
from app.market.provider import SymbolNotFound, normalize_symbol

log = logging.getLogger(__name__)

WINDOW = timedelta(days=1827)  # five years of closes
MIN_RETURNS = 250  # about one year; GARCH needs at least this many
SEED_BITS = 53  # every seed is exact as a JSON number in JavaScript clients
PRICE_STEP = Decimal("0.0001")
PCT_STEP = Decimal("0.01")


class InsufficientHistory(AppError):
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    code = "insufficient_history"


def _dec(value: float, step: Decimal) -> Decimal:
    return Decimal(repr(value)).quantize(step)


def _pct(fraction: float) -> Decimal:
    return _dec(fraction * 100, PCT_STEP)


def _quantiles(by_q: dict[int, float]) -> dict[str, str]:
    return {f"p{q}": str(_dec(v, PRICE_STEP)) for q, v in by_q.items()}


def _spec(model: ModelParam, parameters: dict[str, float], history: stats.Floats) -> Spec:
    """The simulation model from stored parameters."""
    mu, sigma = parameters["mu"], parameters["sigma"]
    if model == "garch":
        g = Garch(
            mu=mu,
            omega=parameters["omega"],
            alpha=parameters["alpha"],
            beta=parameters["beta"],
            nu=parameters["nu"],
            last_variance=parameters["last_variance"],
            log_likelihood=parameters["log_likelihood"],
            observations=int(parameters["observations"]),
        )
        return Spec("garch", mu, sigma, garch=g)
    if model == "bootstrap":
        return Spec("bootstrap", mu, sigma, history=history)
    return Spec(model, mu, sigma)


def _fit(model: ModelParam, r: stats.Floats) -> tuple[ModelParam, str | None, dict[str, float]]:
    """Fitted parameters. GARCH falls back to GBM, and says so, when it cannot be fitted."""
    sigma = float(r.std(ddof=1))
    base = {"mu": 0.0 if model == "random_walk" else float(r.mean()), "sigma": sigma}
    if model != "garch":
        return model, None, base
    try:
        g = fit(r)
    except FitError as e:
        log.info("GARCH fit failed (%s); using GBM", e)
        return "gbm", "garch_fit_failed", base
    return (
        "garch",
        None,
        {
            "mu": g.mu,
            "sigma": sigma,
            "omega": g.omega,
            "alpha": g.alpha,
            "beta": g.beta,
            "nu": g.nu,
            "persistence": g.persistence,
            "half_life": g.half_life,
            "long_run_volatility": float(np.sqrt(g.long_run_variance * stats.TRADING_DAYS)),
            "last_variance": g.last_variance,
            "log_likelihood": g.log_likelihood,
            "observations": float(g.observations),
        },
    )


def _statistics(s: stats.Statistics) -> dict[str, Any]:
    rolling = s.rolling_volatility
    return {
        "observations": s.observations,
        "mean_daily_return": str(_dec(s.mean * 100, Decimal("0.0001"))),
        "annual_volatility": str(_pct(s.annual_volatility)),
        "rolling_volatility_21d": str(_pct(rolling[21])) if 21 in rolling else None,
        "rolling_volatility_63d": str(_pct(rolling[63])) if 63 in rolling else None,
        "skewness": str(_dec(s.skewness, PCT_STEP)),
        "excess_kurtosis": str(_dec(s.excess_kurtosis, PCT_STEP)),
        "max_drawdown": str(_pct(s.max_drawdown)),
        "current_drawdown": str(_pct(s.current_drawdown)),
        "outliers": s.outliers,
        "gaps": s.gaps,
    }


def _result(p: Paths, price: float) -> dict[str, Any]:
    s = summarize(p, price)
    return {
        "quantiles": _quantiles(s.terminal),
        "bands": [{"day": i + 1, **_quantiles(b)} for i, b in enumerate(s.bands)],
        "expected_return": str(_pct(s.expected_return)),
        "volatility": str(_pct(s.volatility)),
        "probability_of_loss": str(_pct(s.probability_of_loss)),
        "downside_probability": str(_pct(s.downside_probability)),
        "var": str(_pct(s.var)),
        "cvar": str(_pct(s.cvar)),
        "max_drawdown": {f"p{q}": str(_pct(v)) for q, v in s.max_drawdown.items()},
    }


class ForecastService:
    def __init__(self, db: Session, now: Callable[[], datetime]) -> None:
        self._db = db
        self._now = now

    def _closes(self, security: Security) -> tuple[list[date], stats.Floats]:
        mine = MarketPrice.security_id == security.id
        last = self._db.scalar(select(func.max(MarketPrice.date)).where(mine))
        if last is None:
            raise InsufficientHistory(security.symbol)
        rows = self._db.execute(
            select(MarketPrice.date, MarketPrice.adj_close)
            .where(mine, MarketPrice.date > last - WINDOW)
            .order_by(MarketPrice.date)
        ).all()
        if len(rows) <= MIN_RETURNS:
            raise InsufficientHistory(security.symbol)
        return [d for d, _ in rows], np.array([float(c) for _, c in rows])

    def _stored(self, security_id: int, q: ForecastQuery, as_of: date) -> Forecast | None:
        return self._db.scalar(
            select(Forecast).where(
                Forecast.security_id == security_id,
                Forecast.model == q.model,
                Forecast.horizon == q.horizon,
                Forecast.paths == q.paths,
                Forecast.data_as_of == as_of,
            )
        )

    def _sibling_fit(
        self, security_id: int, model: ModelParam, as_of: date
    ) -> tuple[ModelParam, str | None, dict[str, float]] | None:
        """A fit already made on the same data for another horizon or path count."""
        row = self._db.scalar(
            select(Forecast)
            .where(
                Forecast.security_id == security_id,
                Forecast.model == model,
                Forecast.data_as_of == as_of,
            )
            .limit(1)
        )
        if row is None:
            return None
        return row.used_model, row.fallback, row.parameters["model"]  # type: ignore[return-value]

    def forecast(self, raw_symbol: str, q: ForecastQuery) -> ForecastOut:
        symbol = normalize_symbol(raw_symbol)
        security = self._db.scalar(select(Security).where(Security.symbol == symbol))
        if security is None:
            raise SymbolNotFound(symbol)
        dates, closes = self._closes(security)
        r = stats.log_returns(closes)
        price = float(closes[-1])
        paths: Paths | None = None

        row = self._stored(security.id, q, dates[-1])
        if row is None:
            used, fallback, params = self._sibling_fit(security.id, q.model, dates[-1]) or _fit(
                q.model, r
            )
            seed = secrets.randbits(SEED_BITS)
            paths = simulate(_spec(used, params, r), q.horizon, q.paths, seed)
            gaps = sum((b - a).days > stats.GAP_DAYS for a, b in pairwise(dates))
            row = Forecast(
                security_id=security.id,
                model=q.model,
                used_model=used,
                fallback=fallback,
                horizon=q.horizon,
                paths=q.paths,
                seed=seed,
                data_from=dates[0],
                data_as_of=dates[-1],
                last_close=Decimal(repr(price)),
                parameters={
                    "model": params,
                    "statistics": _statistics(stats.statistics(closes, gaps)),
                    "numpy": np.__version__,
                },
                result=_result(paths, price),
                created_at=self._now(),
            )
            self._db.add(row)
            try:
                self._db.commit()
            except IntegrityError:
                self._db.rollback()  # a concurrent request stored the same run first
                stored = self._stored(security.id, q, dates[-1])
                assert stored is not None
                row, paths = stored, None

        target = None
        if q.target is not None:
            if paths is None:
                spec = _spec(row.used_model, row.parameters["model"], r)  # type: ignore[arg-type]
                paths = simulate(spec, row.horizon, row.paths, row.seed)
            end, touch = target_probabilities(paths, price, float(q.target))
            target = TargetOut(
                price=q.target, end_probability=_pct(end), touch_probability=_pct(touch)
            )
        return self._out(symbol, security.source, row, target)

    def _out(
        self, symbol: str, source: str, row: Forecast, target: TargetOut | None
    ) -> ForecastOut:
        res = row.result
        return ForecastOut(
            symbol=symbol,
            model=row.model,
            used_model=row.used_model,
            fallback=row.fallback,
            horizon=row.horizon,
            paths=row.paths,
            seed=row.seed,
            price=row.last_close.quantize(PRICE_STEP),
            data_from=row.data_from,
            data_as_of=row.data_as_of,
            statistics=StatisticsOut.model_validate(row.parameters["statistics"]),
            parameters=row.parameters["model"],
            quantiles=Quantiles.model_validate(res["quantiles"]),
            bands=[Band.model_validate(b) for b in res["bands"]],
            expected_return=res["expected_return"],
            volatility=res["volatility"],
            probability_of_loss=res["probability_of_loss"],
            downside_probability=res["downside_probability"],
            var=res["var"],
            cvar=res["cvar"],
            max_drawdown=DrawdownOut.model_validate(res["max_drawdown"]),
            target=target,
            validated=False,
            source=source,
            created_at=row.created_at,
        )

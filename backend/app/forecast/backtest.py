"""Backtest use cases: run walk-forward backtests, score matured forecasts, report both.

A backtest takes tens of seconds, so `start` stores a `running` row and the router runs it after
the response (`run`). Each run is kept with its seed, settings and library versions; a failed run
records why. Stored forecasts are scored once their horizon has passed, on the next read.
"""

import logging
import secrets
from collections.abc import Callable, Sequence
from dataclasses import asdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

import numpy as np
import scipy
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.db import get_engine
from app.forecast import walkforward as wf
from app.forecast.fitting import WINDOW, model_spec
from app.forecast.models import Backtest, Forecast, ForecastEvaluation
from app.forecast.returns import Floats, log_returns
from app.forecast.schemas import (
    HORIZONS,
    BacktestOut,
    BacktestRunOut,
    HorizonBacktestOut,
    LiveOut,
    MetricsOut,
    ModelBacktestOut,
)
from app.forecast.scoring import MODELS, NO_DIRECTION, Metrics, Score, metrics, score
from app.forecast.service import SEED_BITS, InsufficientHistory
from app.forecast.simulation import ModelName, simulate
from app.market.models import MarketPrice, Security
from app.market.provider import SymbolNotFound, normalize_symbol

log = logging.getLogger(__name__)

VERSION = "1"  # of the backtest method; bump when it changes
STALE = timedelta(minutes=30)  # a run still `running` after this was interrupted


def _dec(value: float, places: str) -> Decimal:
    return Decimal(repr(value)).quantize(Decimal(places))


def _metrics_out(m: Metrics) -> MetricsOut:
    def pct(fraction: float) -> Decimal:
        return _dec(fraction * 100, "0.01")

    return MetricsOut(
        count=m.count,
        mae=_dec(m.mae, "0.01"),
        rmse=_dec(m.rmse, "0.01"),
        crps=_dec(m.crps, "0.01"),
        brier=_dec(m.brier, "0.0001"),
        coverage_50=pct(m.coverage_50),
        coverage_90=pct(m.coverage_90),
        directional_accuracy=(
            None if m.directional_accuracy is None else pct(m.directional_accuracy)
        ),
    )


def _score_json(s: Score) -> dict[str, Any]:
    return asdict(s) | {"origin": s.origin.isoformat(), "realised_on": s.realised_on.isoformat()}


def _score(d: dict[str, Any]) -> Score:
    return Score(
        **d
        | {
            "origin": date.fromisoformat(d["origin"]),
            "realised_on": date.fromisoformat(d["realised_on"]),
        }
    )


def _closes(db: Session, security_id: int, until: date | None = None) -> tuple[list[date], Floats]:
    q = select(MarketPrice.date, MarketPrice.adj_close).where(
        MarketPrice.security_id == security_id
    )
    if until is not None:
        q = q.where(MarketPrice.date <= until)
    rows = db.execute(q.order_by(MarketPrice.date)).all()
    return [d for d, _ in rows], np.array([float(c) for _, c in rows])


def run(backtest_id: int, now: Callable[[], datetime]) -> None:
    """Runs a stored `running` backtest to completion, in its own session."""
    with sessionmaker(bind=get_engine())() as db:
        row = db.get(Backtest, backtest_id)
        assert row is not None
        try:
            dates, closes = _closes(db, row.security_id, row.data_as_of)
            result = wf.walk_forward(dates, closes, HORIZONS, row.seed)
            row.result = _result(result)
            row.status = "complete"
        except Exception as e:
            log.exception("backtest %d failed", backtest_id)
            db.rollback()
            row.status, row.error = "failed", type(e).__name__
        row.finished_at = now()
        db.commit()


def _result(w: wf.WalkForward) -> dict[str, Any]:
    def m(x: Metrics | None) -> dict[str, Any] | None:
        return None if x is None else asdict(x)

    return {
        "origins": [d.isoformat() for d in w.origins],
        "split_on": w.split.isoformat(),
        "fallbacks": w.fallbacks,
        "horizons": {
            str(h): {
                "selected": r.selected,
                "models": {
                    model: {
                        "validation": m(x.validation),
                        "test": m(x.test),
                        "validated": x.validated,
                    }
                    for model, x in r.models.items()
                },
            }
            for h, r in wf.evaluate(w).items()
        },
        "scores": {
            model: {str(h): [_score_json(s) for s in ss] for h, ss in by_h.items()}
            for model, by_h in w.scores.items()
        },
    }


class BacktestService:
    def __init__(self, db: Session, now: Callable[[], datetime]) -> None:
        self._db = db
        self._now = now

    def _security(self, raw_symbol: str) -> Security:
        symbol = normalize_symbol(raw_symbol)
        security = self._db.scalar(select(Security).where(Security.symbol == symbol))
        if security is None:
            raise SymbolNotFound(symbol)
        return security

    def _expire_interrupted(self, security_id: int) -> None:
        for row in self._db.scalars(
            select(Backtest).where(
                Backtest.security_id == security_id,
                Backtest.status == "running",
                Backtest.started_at < self._now() - STALE,
            )
        ):
            row.status, row.error, row.finished_at = "failed", "interrupted", self._now()

    def start(self, raw_symbol: str) -> tuple[BacktestOut, int | None]:
        """Stores a `running` backtest on the latest closes and returns its id to run, unless one
        on the same data is running or complete."""
        security = self._security(raw_symbol)
        self._db.scalars(
            select(Security)
            .where(Security.id == security.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).one()
        self._expire_interrupted(security.id)
        dates, closes = _closes(self._db, security.id)
        idx = wf.origins(dates, HORIZONS) if dates else []
        if len(idx) < 2:
            raise InsufficientHistory(security.symbol)
        existing = self._db.scalar(
            select(Backtest.id).where(
                Backtest.security_id == security.id,
                Backtest.version == VERSION,
                Backtest.data_as_of == dates[-1],
                Backtest.status.in_(("running", "complete")),
            )
        )
        new_id: int | None = None
        if existing is None:
            row = Backtest(
                security_id=security.id,
                version=VERSION,
                status="running",
                seed=secrets.randbits(SEED_BITS),
                parameters={
                    "models": list(MODELS),
                    "horizons": list(HORIZONS),
                    "step": wf.STEP,
                    "paths": wf.PATHS,
                    "years": wf.YEARS,
                    "window_days": WINDOW.days,
                    "numpy": np.__version__,
                    "scipy": scipy.__version__,
                },
                data_from=dates[wf.window_start(dates, idx[0])],
                data_as_of=dates[-1],
                started_at=self._now(),
            )
            self._db.add(row)
            self._db.flush()
            new_id = row.id
        self._db.commit()
        return self._out(security, dates, closes), new_id

    def get(self, raw_symbol: str) -> BacktestOut:
        security = self._security(raw_symbol)
        self._expire_interrupted(security.id)
        self._db.commit()
        dates, closes = _closes(self._db, security.id)
        return self._out(security, dates, closes)

    def _score_matured(self, security: Security, dates: Sequence[date], closes: Floats) -> None:
        """Scores each stored forecast whose horizon has passed, once."""
        position = {d: i for i, d in enumerate(dates)}
        pending = self._db.scalars(
            select(Forecast)
            .outerjoin(ForecastEvaluation, ForecastEvaluation.forecast_id == Forecast.id)
            .where(Forecast.security_id == security.id, ForecastEvaluation.id.is_(None))
        ).all()
        for f in pending:
            i = position.get(f.data_as_of)
            if i is None or i + f.horizon >= len(dates):
                continue
            end = i + f.horizon
            r = log_returns(closes[wf.window_start(dates, i) : i + 1])
            spec = model_spec(f.used_model, f.parameters["model"], r)  # type: ignore[arg-type]
            paths = simulate(spec, f.horizon, f.paths, f.seed, keep=(f.horizon,))
            realised = float(np.log(closes[end] / closes[i]))
            s = score(f.data_as_of, dates[end], paths.kept[f.horizon], realised)
            self._db.add(
                ForecastEvaluation(
                    forecast_id=f.id,
                    realised_on=dates[end],
                    realised_close=Decimal(repr(float(closes[end]))),
                    score=_score_json(s),
                    evaluated_at=self._now(),
                )
            )
        try:
            self._db.commit()
        except IntegrityError:
            self._db.rollback()  # a concurrent read scored them first

    def _live(self, security_id: int) -> list[LiveOut]:
        rows = self._db.execute(
            select(Forecast.model, Forecast.horizon, ForecastEvaluation.score)
            .join(ForecastEvaluation, ForecastEvaluation.forecast_id == Forecast.id)
            .where(Forecast.security_id == security_id)
        ).all()
        grouped: dict[tuple[ModelName, int], list[Score]] = {}
        for model, horizon, s in rows:
            grouped.setdefault((model, horizon), []).append(_score(s))
        out = []
        for model in MODELS:
            for h in HORIZONS:
                m = metrics(grouped.get((model, h), []), model not in NO_DIRECTION)
                if m is not None:
                    out.append(LiveOut(model=model, horizon=h, metrics=_metrics_out(m)))
        return out

    def _out(self, security: Security, dates: Sequence[date], closes: Floats) -> BacktestOut:
        self._score_matured(security, dates, closes)
        mine = Backtest.security_id == security.id
        latest = self._db.scalar(select(Backtest).where(mine).order_by(Backtest.id.desc()).limit(1))
        done = self._db.scalar(
            select(Backtest)
            .where(mine, Backtest.status == "complete")
            .order_by(Backtest.data_as_of.desc(), Backtest.id.desc())
            .limit(1)
        )
        return BacktestOut(
            symbol=security.symbol,
            status="none" if latest is None else latest.status,
            run=None if done is None else _run_out(done),
            current=done is not None and bool(dates) and done.data_as_of == dates[-1],
            live=self._live(security.id),
            source=security.source,
        )


def _run_out(row: Backtest) -> BacktestRunOut:
    res = row.result
    assert res is not None and row.finished_at is not None
    origins = res["origins"]

    def m(d: dict[str, Any] | None) -> MetricsOut | None:
        return None if d is None else _metrics_out(Metrics(**d))

    return BacktestRunOut(
        version=row.version,
        seed=row.seed,
        paths=row.parameters["paths"],
        step=row.parameters["step"],
        data_from=row.data_from,
        data_as_of=row.data_as_of,
        first_origin=origins[0],
        split_on=res["split_on"],
        last_origin=origins[-1],
        origins=len(origins),
        fallbacks=res["fallbacks"],
        horizons=[
            HorizonBacktestOut(
                horizon=h,
                selected=r["selected"],
                models=[
                    ModelBacktestOut(
                        model=model,
                        validation=m(r["models"][model]["validation"]),
                        test=m(r["models"][model]["test"]),
                        validated=r["models"][model]["validated"],
                    )
                    for model in MODELS
                ],
            )
            for h, r in ((h, res["horizons"][str(h)]) for h in HORIZONS)
        ],
        started_at=row.started_at,
        finished_at=row.finished_at,
    )

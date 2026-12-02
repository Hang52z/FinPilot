"""Benchmark strategy backtests on stored closes. Stateless: the same closes and assumptions always
give the same result, and the response states both."""

from datetime import date
from decimal import Decimal

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.forecast.service import InsufficientHistory
from app.market.models import MarketPrice, Security
from app.market.provider import SymbolNotFound, normalize_symbol
from app.strategies import backtest as bt
from app.strategies.backtest import StrategyName
from app.strategies.schemas import StrategiesOut, StrategyOut, StrategyQuery

SLACK_DAYS = 7  # history may start this many days after the period start (weekends, holidays)


def _dec(value: float, places: str = "0.01") -> Decimal:
    return Decimal(repr(float(value))).quantize(Decimal(places))


def _pct(fraction: float) -> Decimal:
    return _dec(fraction * 100)


def _start(as_of: date, years: int) -> date:
    try:
        return as_of.replace(year=as_of.year - years)
    except ValueError:  # 29 February
        return as_of.replace(year=as_of.year - years, day=28)


def _out(name: StrategyName, o: bt.Outcome) -> StrategyOut:
    return StrategyOut(
        strategy=name,
        final_value=_dec(o.final_value),
        contributed=_dec(o.contributed),
        invested=_dec(o.invested),
        trades=o.trades,
        costs=_dec(o.costs),
        total_return=_pct(o.total_return),
        annual_return=_pct(o.annual_return),
        max_drawdown=_pct(o.max_drawdown),
        sharpe=None if o.sharpe is None else _dec(o.sharpe),
        sortino=None if o.sortino is None else _dec(o.sortino),
        cvar=_pct(o.cvar),
    )


class StrategyService:
    def __init__(self, db: Session) -> None:
        self._db = db

    def compare(self, raw_symbol: str, q: StrategyQuery) -> StrategiesOut:
        symbol = normalize_symbol(raw_symbol)
        security = self._db.scalar(select(Security).where(Security.symbol == symbol))
        if security is None:
            raise SymbolNotFound(symbol)
        mine = MarketPrice.security_id == security.id
        first, last = self._db.execute(
            select(func.min(MarketPrice.date), func.max(MarketPrice.date)).where(mine)
        ).one()
        if first is None or last is None:
            raise InsufficientHistory(symbol)
        start = _start(last, q.years)
        if (first - start).days > SLACK_DAYS:
            raise InsufficientHistory(symbol)
        rows = self._db.execute(
            select(MarketPrice.date, MarketPrice.adj_close)
            .where(mine, MarketPrice.date >= start)
            .order_by(MarketPrice.date)
        ).all()
        dates = [d for d, _ in rows]
        closes = np.array([float(c) for _, c in rows])
        costs = bt.Costs(fee=float(q.fee), slippage=float(q.slippage) / 100)
        monthly = q.mode == "monthly"
        months = q.months if q.mode == "staged" else q.years * 12
        plan = bt.plan(q.mode, closes, dates, months, float(q.monthly), float(q.dip) / 100)
        results = {name: bt.replay(closes, dates, x, costs) for name, x in plan.items()}
        return StrategiesOut(
            symbol=symbol,
            currency=security.currency,
            years=q.years,
            mode=q.mode,
            months=months,
            monthly=q.monthly if monthly else None,
            contributed=_dec(results["dca"].contributed),
            tranche=None if monthly else _pct(bt.TRANCHE),
            fee=q.fee,
            slippage=q.slippage,
            dip=q.dip,
            data_from=dates[0],
            data_as_of=dates[-1],
            strategies=[_out(name, o) for name, o in results.items()],
            source=security.source,
        )

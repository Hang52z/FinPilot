from collections.abc import Callable
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.forecast import backtest
from app.forecast.backtest import BacktestService
from app.forecast.schemas import BacktestOut, ForecastOut, ForecastQuery
from app.forecast.service import ForecastService
from app.market.router import get_clock

Clock = Annotated[Callable[[], datetime], Depends(get_clock)]
Db = Annotated[Session, Depends(get_db)]


def get_service(db: Db, clock: Clock) -> ForecastService:
    return ForecastService(db, clock)


def get_backtests(db: Db, clock: Clock) -> BacktestService:
    return BacktestService(db, clock)


Service = Annotated[ForecastService, Depends(get_service)]
Backtests = Annotated[BacktestService, Depends(get_backtests)]

forecast = APIRouter(prefix="/forecast", tags=["forecast"])


@forecast.get("/{symbol}", response_model=ForecastOut)
def price_forecast(
    service: Service, symbol: str, query: Annotated[ForecastQuery, Query()]
) -> ForecastOut:
    return service.forecast(symbol, query)


@forecast.get("/{symbol}/backtest", response_model=BacktestOut)
def backtest_results(service: Backtests, symbol: str) -> BacktestOut:
    return service.get(symbol)


@forecast.post(
    "/{symbol}/backtest", response_model=BacktestOut, status_code=status.HTTP_202_ACCEPTED
)
def start_backtest(
    service: Backtests, symbol: str, clock: Clock, background: BackgroundTasks
) -> BacktestOut:
    out, run_id = service.start(symbol)
    if run_id is not None:
        background.add_task(backtest.run, run_id, clock)
    return out

from collections.abc import Callable
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.forecast.schemas import ForecastOut, ForecastQuery
from app.forecast.service import ForecastService
from app.market.router import get_clock


def get_service(
    db: Annotated[Session, Depends(get_db)],
    clock: Annotated[Callable[[], datetime], Depends(get_clock)],
) -> ForecastService:
    return ForecastService(db, clock)


Service = Annotated[ForecastService, Depends(get_service)]

forecast = APIRouter(prefix="/forecast", tags=["forecast"])


@forecast.get("/{symbol}", response_model=ForecastOut)
def price_forecast(
    service: Service, symbol: str, query: Annotated[ForecastQuery, Query()]
) -> ForecastOut:
    return service.forecast(symbol, query)

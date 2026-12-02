from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.strategies.schemas import StrategiesOut, StrategyQuery
from app.strategies.service import StrategyService


def get_service(db: Annotated[Session, Depends(get_db)]) -> StrategyService:
    return StrategyService(db)


strategies = APIRouter(prefix="/strategies", tags=["strategies"])


@strategies.get("/{symbol}", response_model=StrategiesOut)
def compare_strategies(
    service: Annotated[StrategyService, Depends(get_service)],
    symbol: str,
    query: Annotated[StrategyQuery, Query()],
) -> StrategiesOut:
    return service.compare(symbol, query)

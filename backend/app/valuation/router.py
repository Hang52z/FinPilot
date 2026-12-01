from collections.abc import Callable
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.fundamentals.router import get_service as get_fundamentals_service
from app.fundamentals.service import FundamentalsService
from app.market.router import get_clock
from app.market.router import get_service as get_market_service
from app.market.service import MarketService
from app.valuation.schemas import AssumptionsIn, PeersOut, ValuationOut
from app.valuation.service import ValuationService

MAX_PEERS = 5


def get_service(
    db: Annotated[Session, Depends(get_db)],
    fundamentals: Annotated[FundamentalsService, Depends(get_fundamentals_service)],
    market: Annotated[MarketService, Depends(get_market_service)],
    clock: Annotated[Callable[[], datetime], Depends(get_clock)],
) -> ValuationService:
    return ValuationService(db, fundamentals, market, clock)


Service = Annotated[ValuationService, Depends(get_service)]

valuation = APIRouter(prefix="/valuation", tags=["valuation"])


@valuation.get("/{symbol}", response_model=ValuationOut)
def company_valuation(
    service: Service, symbol: str, assumptions: Annotated[AssumptionsIn, Query()]
) -> ValuationOut:
    return service.valuation(symbol, assumptions)


@valuation.get("/{symbol}/peers", response_model=PeersOut)
def peer_comparison(
    service: Service,
    symbol: str,
    symbols: Annotated[list[str], Query(min_length=1, max_length=MAX_PEERS)],
) -> PeersOut:
    return service.peers(symbol, symbols)

from collections.abc import Callable
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Response, status
from sqlalchemy.orm import Session

from app.auth.router import User
from app.core.clock import get_clock
from app.core.db import get_db
from app.market.router import get_service as get_market_service
from app.market.service import MarketService
from app.portfolio.schemas import (
    FxRateIn,
    FxRateOut,
    PortfolioOut,
    PortfolioUpdate,
    ScenarioIn,
    ScenarioOut,
    TransactionFields,
    TransactionIn,
    TransactionOut,
    TransactionsOut,
)
from app.portfolio.service import PortfolioService, simulate


def get_service(
    db: Annotated[Session, Depends(get_db)],
    market: Annotated[MarketService, Depends(get_market_service)],
    clock: Annotated[Callable[[], datetime], Depends(get_clock)],
    user: User,
) -> PortfolioService:
    return PortfolioService(db, market, clock, user.id)


Service = Annotated[PortfolioService, Depends(get_service)]
CurrencyCode = Annotated[str, Path(pattern=r"^[A-Z]{3}$")]

portfolio = APIRouter(prefix="/portfolio", tags=["portfolio"])


@portfolio.get("", response_model=PortfolioOut)
def get_portfolio(service: Service) -> PortfolioOut:
    return service.summary()


@portfolio.patch("", status_code=status.HTTP_204_NO_CONTENT)
def update_portfolio(service: Service, body: PortfolioUpdate) -> None:
    service.set_base_currency(body.base_currency)


@portfolio.put("/fx/{currency}", response_model=FxRateOut)
def set_fx_rate(service: Service, currency: CurrencyCode, body: FxRateIn) -> FxRateOut:
    return service.set_fx_rate(currency, body)


@portfolio.get("/transactions", response_model=TransactionsOut)
def list_transactions(service: Service) -> TransactionsOut:
    return service.transactions()


@portfolio.post("/transactions", response_model=TransactionOut, status_code=status.HTTP_201_CREATED)
def create_transaction(service: Service, body: TransactionIn, response: Response) -> TransactionOut:
    transaction, created = service.create(body)
    if not created:
        response.status_code = status.HTTP_200_OK
    return transaction


@portfolio.put("/transactions/{transaction_id}", response_model=TransactionOut)
def update_transaction(
    service: Service, transaction_id: int, body: TransactionFields
) -> TransactionOut:
    return service.update(transaction_id, body)


@portfolio.delete("/transactions/{transaction_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_transaction(service: Service, transaction_id: int) -> None:
    service.delete(transaction_id)


@portfolio.post("/scenario", response_model=ScenarioOut)
def position_scenario(body: ScenarioIn) -> ScenarioOut:
    """Stateless: never reads or changes the recorded portfolio."""
    return simulate(body)

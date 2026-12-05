from collections.abc import Callable
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.alerts.schemas import AlertIn, AlertOut, AlertsOut, AlertUpdate
from app.alerts.service import AlertService
from app.auth.router import User
from app.core.clock import get_clock
from app.core.db import get_db
from app.market.router import get_service as get_market_service
from app.market.service import MarketService


def get_service(
    db: Annotated[Session, Depends(get_db)],
    market: Annotated[MarketService, Depends(get_market_service)],
    clock: Annotated[Callable[[], datetime], Depends(get_clock)],
    user: User,
) -> AlertService:
    return AlertService(db, market, clock, user.id)


Service = Annotated[AlertService, Depends(get_service)]

alerts = APIRouter(prefix="/alerts", tags=["alerts"])


@alerts.get("", response_model=AlertsOut)
def list_alerts(service: Service) -> AlertsOut:
    return service.alerts()


@alerts.post("", response_model=AlertOut, status_code=status.HTTP_201_CREATED)
def create_alert(service: Service, body: AlertIn) -> AlertOut:
    return service.create(body)


@alerts.patch("/{alert_id}", response_model=AlertOut)
def update_alert(service: Service, alert_id: int, body: AlertUpdate) -> AlertOut:
    return service.update(alert_id, body)


@alerts.delete("/{alert_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_alert(service: Service, alert_id: int) -> None:
    service.delete(alert_id)

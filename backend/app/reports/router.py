from collections.abc import Callable
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.auth.router import User
from app.core.clock import get_clock
from app.core.db import get_db
from app.reports.schemas import ReportOut, ReportsOut
from app.reports.service import ReportService


def get_service(
    db: Annotated[Session, Depends(get_db)],
    clock: Annotated[Callable[[], datetime], Depends(get_clock)],
    user: User,
) -> ReportService:
    return ReportService(db, clock, user.id)


Service = Annotated[ReportService, Depends(get_service)]

reports = APIRouter(prefix="/reports", tags=["reports"])


@reports.get("", response_model=ReportsOut)
def list_reports(service: Service) -> ReportsOut:
    return service.reports()


@reports.get("/latest", response_model=ReportOut)
def latest_report(service: Service) -> ReportOut:
    """The latest complete report."""
    return service.report(None)


@reports.get("/{market_date}", response_model=ReportOut)
def report(service: Service, market_date: date) -> ReportOut:
    return service.report(market_date)

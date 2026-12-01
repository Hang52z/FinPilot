from collections.abc import Callable, Iterator
from datetime import datetime
from functools import lru_cache
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.db import get_db, get_engine
from app.fundamentals.provider import FilingsProvider
from app.fundamentals.schemas import FilingsOut, FundamentalsOut, PeriodParam
from app.fundamentals.sec import SecProvider
from app.fundamentals.service import FundamentalsService
from app.market.quota import ProviderLimits, UsageGuard
from app.market.router import get_clock


@lru_cache
def _http_client() -> httpx.Client:
    # The company facts file is several megabytes for large filers.
    return httpx.Client(timeout=30.0)


def get_filings_provider() -> Iterator[FilingsProvider | None]:
    settings = get_settings()
    if settings.sec_user_agent is None:
        yield None
        return
    limits = ProviderLimits(
        requests_per_hour=settings.sec_max_requests_per_hour,
        requests_per_day=settings.sec_max_requests_per_day,
    )
    guard = UsageGuard(sessionmaker(bind=get_engine()), "sec", limits)
    yield SecProvider(
        settings.sec_user_agent,
        guard,
        _http_client(),
        data_url=settings.sec_data_url,
        www_url=settings.sec_www_url,
    )


def get_service(
    db: Annotated[Session, Depends(get_db)],
    provider: Annotated[FilingsProvider | None, Depends(get_filings_provider)],
    clock: Annotated[Callable[[], datetime], Depends(get_clock)],
) -> FundamentalsService:
    return FundamentalsService(db, provider, clock)


Service = Annotated[FundamentalsService, Depends(get_service)]

fundamentals = APIRouter(prefix="/fundamentals", tags=["fundamentals"])


@fundamentals.get("/{symbol}", response_model=FundamentalsOut)
def company_fundamentals(
    service: Service, symbol: str, period: PeriodParam = "annual"
) -> FundamentalsOut:
    return service.fundamentals(symbol, period)


@fundamentals.get("/{symbol}/filings", response_model=FilingsOut)
def company_filings(service: Service, symbol: str) -> FilingsOut:
    return service.filings(symbol)

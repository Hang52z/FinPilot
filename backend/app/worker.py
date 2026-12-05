"""Background worker: runs the daily job, independent of the app.

    python -m app.worker        # the `worker` service in docker-compose.yml

Every minute: build the report of the latest NYSE session whose closing data is ready (once; failed
attempts are retried), then deliver the latest report at the user's daily time. Every step is
idempotent, so a restart or a second run never sends anything twice.
"""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.orm import Session, sessionmaker

from app.agent.llm import LLMProvider
from app.agent.router import get_llm
from app.alerts.service import AlertService
from app.core.config import get_settings
from app.core.db import get_engine
from app.forecast.backtest import BacktestService
from app.forecast.service import ForecastService
from app.fundamentals.provider import FilingsProvider
from app.fundamentals.router import get_filings_provider
from app.fundamentals.service import FundamentalsService
from app.market.calendar import latest_session
from app.market.provider import MarketDataProvider
from app.market.router import get_provider
from app.market.service import MarketService
from app.notifications.push import PushProvider
from app.notifications.router import get_push
from app.notifications.service import NotificationService
from app.portfolio.service import PortfolioService
from app.reports.service import ReportService, Services

log = logging.getLogger("app.worker")
INTERVAL_SECONDS = 60


@dataclass(frozen=True)
class Deps:
    market: MarketDataProvider | None
    filings: FilingsProvider | None
    push: PushProvider | None
    llm: LLMProvider | None
    max_tokens: int = 1024


def services(db: Session, deps: Deps, now: Callable[[], datetime]) -> Services:
    market = MarketService(db, deps.market, now)
    return Services(
        market=market,
        fundamentals=FundamentalsService(db, deps.filings, now),
        forecast=ForecastService(db, now),
        backtests=BacktestService(db, now),
        portfolio=PortfolioService(db, market, now),
        alerts=AlertService(db, market, now),
        notifications=NotificationService(db, now, deps.push),
    )


def run_once(db: Session, deps: Deps, now: Callable[[], datetime]) -> None:
    sv = services(db, deps, now)
    reports = ReportService(db, now, deps.llm, deps.max_tokens)
    language = sv.notifications.preferences().language
    report = reports.run(latest_session(now()), sv, language)
    if report is not None:
        log.info("report %s: %s %s", report.market_date, report.status, report.error or "")
    reports.deliver(sv.notifications)


def utcnow() -> datetime:
    return datetime.now(UTC)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    deps = Deps(
        market=next(get_provider()),
        filings=next(get_filings_provider()),
        push=get_push(),
        llm=get_llm(),
        max_tokens=get_settings().llm_max_output_tokens,
    )
    log.info("worker started")
    while True:
        try:
            with sessionmaker(bind=get_engine())() as db:
                run_once(db, deps, utcnow)
        except Exception:
            log.exception("worker run failed")
        time.sleep(INTERVAL_SECONDS)


if __name__ == "__main__":
    main()

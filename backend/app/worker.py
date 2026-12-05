"""Background worker: runs the daily job, independent of the app.

    python -m app.worker        # the `worker` service in docker-compose.yml

Every minute, for each user: build their report of the latest NYSE session whose closing data is
ready (once; failed attempts are retried), then deliver their latest report at their daily time.
Every step is idempotent, so a restart or a second run never sends anything twice.
"""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.agent.llm import LLMProvider
from app.agent.router import get_llm
from app.alerts.service import AlertService
from app.auth.models import User
from app.core.clock import utcnow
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


def services(db: Session, deps: Deps, now: Callable[[], datetime], user_id: int) -> Services:
    market = MarketService(db, deps.market, now)
    return Services(
        market=market,
        fundamentals=FundamentalsService(db, deps.filings, now),
        forecast=ForecastService(db, now),
        backtests=BacktestService(db, now),
        portfolio=PortfolioService(db, market, now, user_id),
        alerts=AlertService(db, market, now, user_id),
        notifications=NotificationService(db, now, deps.push, user_id),
    )


def run_user(db: Session, deps: Deps, now: Callable[[], datetime], user_id: int) -> None:
    sv = services(db, deps, now, user_id)
    reports = ReportService(db, now, user_id, deps.llm, deps.max_tokens)
    language = sv.notifications.preferences().language
    report = reports.run(latest_session(now()), sv, language)
    if report is not None:
        log.info(
            "report %s user %s: %s %s",
            report.market_date,
            user_id,
            report.status,
            report.error or "",
        )
    reports.deliver(sv.notifications)


def run_once(db: Session, deps: Deps, now: Callable[[], datetime]) -> None:
    for user_id in list(db.scalars(select(User.id).order_by(User.id))):
        try:
            run_user(db, deps, now, user_id)
        except Exception:  # one user's failure does not stop the others
            db.rollback()
            log.exception("worker run failed for user %s", user_id)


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

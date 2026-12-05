"""The daily job and the report it produces.

After each NYSE trading day's close data is ready, for each user and every stock in their
watchlist, portfolio and alerts: sync prices, update the 30-day forecast and score matured
forecasts (model evaluation), refresh SEC filings, check the alerts, then store a structured report
with an optional model-written summary. A stock whose price did not update is marked stale and
never fires an alert; when none updated, the report fails and is retried, so a report is never
built from old data.
The report is delivered to the inbox at the user's daily time. Prices, forecasts and filings are
shared and stored once, so a stock several users follow is fetched and modelled once.
"""

import contextlib
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import status
from sqlalchemy import Select, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.agent.evidence import unsupported_numbers
from app.agent.llm import LLMProvider, LLMUnavailable, TextDelta
from app.alerts import rules
from app.alerts.service import AlertService
from app.core.errors import AppError
from app.forecast.backtest import BacktestService
from app.forecast.schemas import ForecastQuery
from app.forecast.service import ForecastService
from app.fundamentals.service import FundamentalsService
from app.market.service import MarketService
from app.notifications.service import NotificationService
from app.portfolio.service import PortfolioService
from app.reports.models import Report
from app.reports.schemas import ReportOut, ReportsOut, ReportSummaryOut

log = logging.getLogger(__name__)

HORIZON = 30  # trading days
MAX_ATTEMPTS = 6
RETRY_AFTER = timedelta(minutes=30)
INTERRUPTED_AFTER = timedelta(hours=2)
FILINGS_LOOKBACK = timedelta(days=7)  # for the first report
LIST_SIZE = 30

SUMMARY = """You summarise a daily report on the user's US stocks. Today is {day}.
Use only the JSON data the user sends; never add numbers that are not in it.
- 3 to 6 short bullet points: the largest moves, notable forecast risks, new SEC filings, the
  portfolio, and alerts.
- Prices are daily closes, never real-time. Name any stock with "fresh": false as not updated.
- Forecasts are model distributions, not predictions; say when "validated" is false.
- No buy or sell recommendations.
- Write in {language}."""
LANGUAGES = {"en": "English", "zh": "Simplified Chinese"}


class ReportNotFound(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "report_not_found"


@dataclass
class Services:
    market: MarketService
    fundamentals: FundamentalsService
    forecast: ForecastService
    backtests: BacktestService
    portfolio: PortfolioService
    alerts: AlertService
    notifications: NotificationService


def s(value: Decimal | None) -> str | None:
    return None if value is None else format(value, "f")


def _summary_out(r: Report) -> ReportSummaryOut:
    stocks = len((r.data or {}).get("stocks", []))
    return ReportSummaryOut(
        market_date=r.market_date,
        status=r.status,
        error=r.error,
        stocks=stocks,
        finished_at=r.finished_at,
    )


class ReportService:
    def __init__(
        self,
        db: Session,
        now: Callable[[], datetime],
        user_id: int,
        llm: LLMProvider | None = None,
        max_tokens: int = 1024,
    ) -> None:
        self.db = db
        self.now = now
        self.user_id = user_id
        self.llm = llm
        self.max_tokens = max_tokens

    def _mine(self) -> Select[Report]:
        return select(Report).where(Report.user_id == self.user_id)

    # Reading --------------------------------------------------------------------------------

    def reports(self) -> ReportsOut:
        rows = self.db.scalars(self._mine().order_by(Report.market_date.desc()).limit(LIST_SIZE))
        return ReportsOut(reports=[_summary_out(r) for r in rows])

    def report(self, day: date | None) -> ReportOut:
        """`day` None: the latest complete report."""
        q = self._mine()
        if day is None:
            q = q.where(Report.status == "complete").order_by(Report.market_date.desc()).limit(1)
        else:
            q = q.where(Report.market_date == day)
        r = self.db.scalar(q)
        if r is None:
            raise ReportNotFound()
        return ReportOut(
            **_summary_out(r).model_dump(),
            data=r.data,
            summary=r.summary,
            summary_error=r.summary_error,
            summary_unsupported=r.summary_unsupported,
            model=r.model,
            input_tokens=r.input_tokens,
            output_tokens=r.output_tokens,
        )

    # The daily job --------------------------------------------------------------------------

    def _claim(self, day: date) -> Report | None:
        """The report row to (re)build now, or None when it is done or another run has it."""
        now = self.now()
        self.db.execute(
            insert(Report)
            .values(
                user_id=self.user_id, market_date=day, status="running", attempts=0, started_at=now
            )
            .on_conflict_do_nothing(index_elements=["user_id", "market_date"])
        )
        self.db.commit()
        r = self.db.scalar(
            self._mine().where(Report.market_date == day).with_for_update(skip_locked=True)
        )
        if r is None:
            return None
        if r.attempts > 0:  # an earlier attempt
            retry = (
                r.status == "failed"
                and r.attempts < MAX_ATTEMPTS
                and r.finished_at is not None
                and now - r.finished_at >= RETRY_AFTER
            )
            interrupted = r.status == "running" and now - r.started_at >= INTERRUPTED_AFTER
            if not (retry or interrupted):
                self.db.commit()
                return None
        r.status, r.attempts, r.started_at, r.error = "running", r.attempts + 1, now, None
        self.db.commit()
        return r

    def run(self, day: date, sv: Services, language: str) -> Report | None:
        symbols = self._symbols(sv)
        if not symbols:
            return None  # nothing to report on
        report = self._claim(day)
        if report is None:
            return None
        try:
            self._build(report, day, symbols, sv, language)
        except Exception:
            log.exception("daily report for %s (user %s) failed", day, self.user_id)
            self.db.rollback()
            report = self.db.get(Report, report.id)
            assert report is not None
            report.status, report.error = "failed", "internal_error"
        report.finished_at = self.now()
        self.db.commit()
        return report

    def _symbols(self, sv: Services) -> list[str]:
        watched = {i.symbol for i in sv.market.watchlist(self.user_id).items}
        held = {h.symbol for h in sv.portfolio.summary().holdings}
        return sorted(watched | held | sv.alerts.symbols())

    def _build(
        self, report: Report, day: date, symbols: list[str], sv: Services, language: str
    ) -> None:
        previous = self.db.scalar(
            select(Report.market_date)
            .where(
                Report.user_id == self.user_id,
                Report.status == "complete",
                Report.market_date < day,
            )
            .order_by(Report.market_date.desc())
            .limit(1)
        )
        since = previous or day - FILINGS_LOOKBACK
        stocks: list[dict[str, Any]] = []
        observations: dict[str, rules.Observation] = {}
        for symbol in symbols:
            entry, obs = self._stock(symbol, day, since, sv)
            stocks.append(entry)
            if obs is not None:
                observations[symbol] = obs
        if not observations:
            report.status, report.error = "failed", "data_not_updated"
            report.data = {"market_date": day.isoformat(), "stocks": stocks}
            return

        portfolio, portfolio_obs = self._portfolio(day, sv)
        fired = sv.alerts.evaluate(day, observations, portfolio_obs, sv.notifications)
        data: dict[str, Any] = {
            "market_date": day.isoformat(),
            "generated_at": self.now().isoformat(),
            "source": "tiingo",
            "stocks": stocks,
            "portfolio": portfolio,
            "alerts": fired,
        }
        report.data = data
        report.status = "complete"
        self._summarise(report, day, data, language)

    def _stock(
        self, symbol: str, day: date, since: date, sv: Services
    ) -> tuple[dict[str, Any], rules.Observation | None]:
        entry: dict[str, Any] = {"symbol": symbol, "fresh": False}
        try:
            stock = sv.market.stock(symbol)
        except AppError as exc:
            entry["error"] = type(exc).code
            return entry, None
        last = stock.last_close
        entry |= {
            "name": stock.name,
            "currency": stock.currency,
            "close": s(last.close) if last else None,
            "date": last.date.isoformat() if last else None,
            "change_pct": s(last.change_pct) if last else None,
            "fresh": last is not None and last.date == day,
        }
        if last is None or last.date != day:
            return entry, None  # the price did not update: no forecast, no alerts

        volatility = drawdown = downside = None
        try:
            f = sv.forecast.forecast(symbol, ForecastQuery(horizon=HORIZON))
            volatility = f.statistics.rolling_volatility_21d
            drawdown = f.statistics.current_drawdown
            downside = f.downside_probability
            entry["forecast"] = {
                "horizon": f.horizon,
                "model": f.used_model,
                "p5": s(f.quantiles.p5),
                "p50": s(f.quantiles.p50),
                "p95": s(f.quantiles.p95),
                "probability_of_loss": s(f.probability_of_loss),
                "downside_probability": s(downside),
                "validated": f.validated,
            }
        except AppError as exc:
            entry["forecast"] = None
            entry["forecast_error"] = type(exc).code
        with contextlib.suppress(AppError):
            sv.backtests.get(symbol)  # scores forecasts whose horizon has passed

        filings: tuple[rules.Filing, ...] = ()
        try:
            filings = tuple(
                rules.Filing(f.accession, f.form, f.filed, tuple(f.items), f.url)
                for f in sv.fundamentals.filings(symbol).filings[:20]
            )
            entry["filings"] = [
                {"form": f.form, "filed": f.filed.isoformat(), "items": list(f.items), "url": f.url}
                for f in filings
                if f.filed > since
            ]
        except AppError:
            entry["filings"] = None  # e.g. an ETF: no SEC registrant

        growth: tuple[Decimal | None, Decimal | None] = (None, None)
        if any(f.form in rules.PERIODIC and f.filed > since for f in filings):
            try:
                periods = sv.fundamentals.fundamentals(symbol, "quarterly").periods
                if periods:
                    growth = (periods[-1].revenue_growth, periods[-1].earnings_growth)
            except AppError:
                pass

        previous = last.close - last.change if last.change is not None else None
        obs = rules.Observation(
            day=day,
            close=last.close,
            previous_close=previous,
            change_pct=last.change_pct,
            volatility=volatility,
            drawdown=drawdown,
            downside=downside,
            filings=filings,
            revenue_growth=growth[0],
            earnings_growth=growth[1],
        )
        return entry, obs

    def _portfolio(
        self, day: date, sv: Services
    ) -> tuple[dict[str, Any] | None, rules.Observation | None]:
        p = sv.portfolio.summary()
        if p.transactions == 0:
            return None, None
        t, c = p.totals, p.concentration
        data = {
            "base_currency": p.base_currency,
            "total_value": s(t.total_value),
            "unrealized_gain": s(t.gain),
            "unrealized_gain_pct": s(t.gain_pct),
            "cash": s(t.cash),
            "volatility": s(p.risk.volatility) if p.risk else None,
            "largest": c.largest_symbol if c else None,
            "largest_weight": s(c.largest) if c else None,
            "prices_as_of": p.prices_as_of.isoformat() if p.prices_as_of else None,
        }
        current = p.prices_as_of == day and c is not None
        obs = (
            rules.Observation(day, concentration=c.largest, largest=c.largest_symbol)
            if current and c
            else None
        )
        return data, obs

    def _summarise(self, report: Report, day: date, data: dict[str, Any], language: str) -> None:
        if self.llm is None:
            report.summary_error = "llm_not_configured"
            return
        text_data = json.dumps(data, ensure_ascii=False)
        messages = [
            {"role": "system", "content": SUMMARY.format(day=day, language=LANGUAGES[language])},
            {"role": "user", "content": text_data},
        ]
        text = ""
        try:
            for item in self.llm.stream(messages, [], self.max_tokens):
                if isinstance(item, TextDelta):
                    text += item.text
                else:
                    report.input_tokens, report.output_tokens = (
                        item.input_tokens,
                        item.output_tokens,
                    )
        except LLMUnavailable:
            report.summary_error = LLMUnavailable.code
            return
        report.model = self.llm.model
        report.summary = text.strip() or None
        report.summary_unsupported = unsupported_numbers(text, [text_data])

    # Delivery -------------------------------------------------------------------------------

    def deliver(self, notifications: NotificationService) -> int | None:
        """Put the latest undelivered report in the inbox once the user's daily time has come
        (on the day it was finished, or right away when that time has passed)."""
        r = self.db.scalar(
            self._mine()
            .where(Report.status == "complete", Report.delivered_at.is_(None))
            .order_by(Report.market_date.desc())
            .limit(1)
        )
        if r is None or r.finished_at is None:
            return None
        prefs = notifications.preferences()
        zone = ZoneInfo(prefs.timezone)
        now = self.now()
        due = datetime.combine(r.finished_at.astimezone(zone).date(), prefs.daily_time, zone)
        if now < due:
            return None
        day = r.market_date.isoformat()
        payload = {"type": "report", "date": day, "count": len((r.data or {}).get("stocks", []))}
        created = notifications.notify("report", f"report:{day}", payload, f"/report/{day}")
        # Older undelivered reports are superseded by this one.
        self.db.execute(
            update(Report)
            .where(
                Report.user_id == self.user_id,
                Report.delivered_at.is_(None),
                Report.market_date <= r.market_date,
            )
            .values(delivered_at=now)
        )
        self.db.commit()
        return created

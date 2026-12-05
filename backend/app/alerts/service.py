"""Use cases: manage alert rules, and check them against a market day's observations."""

from collections.abc import Callable, Mapping
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from fastapi import status
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.alerts import rules
from app.alerts.models import Alert
from app.alerts.schemas import AlertIn, AlertOut, AlertsOut, AlertUpdate, check_threshold
from app.core.errors import AppError
from app.market.service import MarketService
from app.notifications.service import NotificationService

MAX_ALERTS = 100


class AlertNotFound(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "alert_not_found"


class TooManyAlerts(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "too_many_alerts"


class InvalidThreshold(AppError):
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    code = "invalid_threshold"


def _plain(value: Decimal | None) -> Decimal | None:
    """Stored with 4 places; shown as entered: 160.0000 -> 160."""
    return None if value is None else Decimal(format(value.normalize(), "f"))


def _out(a: Alert) -> AlertOut:
    return AlertOut(
        id=a.id,
        kind=a.kind,
        symbol=a.symbol,
        threshold=_plain(a.threshold),
        cooldown_days=a.cooldown_days,
        enabled=a.enabled,
        last_fired_on=a.last_fired_on,
        created_at=a.created_at,
    )


def _s(value: Decimal | None) -> str | None:
    return None if value is None else format(value, "f")


class AlertService:
    def __init__(
        self, db: Session, market: MarketService, now: Callable[[], datetime], user_id: int
    ) -> None:
        self.db = db
        self.market = market
        self.now = now
        self.user_id = user_id

    def _mine(self) -> Select[Alert]:
        return select(Alert).where(Alert.user_id == self.user_id)

    def alerts(self) -> AlertsOut:
        rows = self.db.scalars(self._mine().order_by(Alert.id))
        return AlertsOut(alerts=[_out(a) for a in rows])

    def _get(self, alert_id: int) -> Alert:
        alert = self.db.get(Alert, alert_id)
        if alert is None or alert.user_id != self.user_id:
            raise AlertNotFound()
        return alert

    def create(self, data: AlertIn) -> AlertOut:
        count = select(func.count()).select_from(Alert).where(Alert.user_id == self.user_id)
        if (self.db.scalar(count) or 0) >= MAX_ALERTS:
            raise TooManyAlerts()
        symbol = None
        if data.symbol is not None:
            symbol = self.market.get_or_create_security(data.symbol).symbol
        now = self.now()
        # Earnings alerts start from today: earlier filings never fire.
        state = {"seen": now.date().isoformat()} if data.kind == "earnings" else {}
        alert = Alert(
            user_id=self.user_id,
            kind=data.kind,
            symbol=symbol,
            threshold=data.threshold,
            cooldown_days=data.cooldown_days,
            enabled=True,
            state=state,
            created_at=now,
        )
        self.db.add(alert)
        self.db.commit()
        return _out(alert)

    def update(self, alert_id: int, data: AlertUpdate) -> AlertOut:
        alert = self._get(alert_id)
        if data.threshold is not None:
            try:
                check_threshold(alert.kind, data.threshold)
            except ValueError as exc:
                raise InvalidThreshold() from exc
            alert.threshold = data.threshold
            alert.state = {}  # a new threshold starts a new crossing
        if data.enabled is not None:
            alert.enabled = data.enabled
        if data.cooldown_days is not None:
            alert.cooldown_days = data.cooldown_days
        self.db.commit()
        return _out(alert)

    def delete(self, alert_id: int) -> None:
        self.db.delete(self._get(alert_id))
        self.db.commit()

    def symbols(self) -> set[str]:
        rows = self.db.scalars(
            select(Alert.symbol).where(
                Alert.user_id == self.user_id, Alert.enabled, Alert.symbol.is_not(None)
            )
        )
        return {s for s in rows if s is not None}

    def evaluate(
        self,
        day: date,
        stocks: Mapping[str, rules.Observation],
        portfolio: rules.Observation | None,
        notifications: NotificationService,
    ) -> list[int]:
        """Check every enabled alert whose data is current for `day`; returns new notifications."""
        created: list[int] = []
        for alert in self.db.scalars(self._mine().where(Alert.enabled).order_by(Alert.id)):
            obs = portfolio if alert.kind == "concentration" else stocks.get(alert.symbol or "")
            if obs is None:
                continue  # stale or missing data never fires an alert
            result = rules.check(alert.kind, alert.threshold, alert.state, obs)
            alert.state = result.state
            if not result.fired or not rules.cooled(alert.last_fired_on, day, alert.cooldown_days):
                continue
            alert.last_fired_on = day
            symbol = obs.largest if alert.kind == "concentration" else alert.symbol
            payload: dict[str, Any] = {
                "type": "alert",
                "alert": alert.kind,
                "alert_id": alert.id,
                "symbol": symbol,
                "value": _s(result.value),
                "threshold": _s(_plain(alert.threshold)),
                "date": day.isoformat(),
            }
            if result.filing is not None:
                f = result.filing
                payload |= {
                    "type": "earnings",
                    "form": f.form,
                    "filed": f.filed.isoformat(),
                    "items": list(f.items),
                    "filing_url": f.url,
                    "revenue_growth": _s(obs.revenue_growth),
                    "earnings_growth": _s(obs.earnings_growth),
                }
            url = "/portfolio" if alert.kind == "concentration" else f"/stock/{alert.symbol}"
            notification = notifications.notify(
                rules.category(alert.kind), f"alert:{alert.id}:{day.isoformat()}", payload, url
            )
            if notification is not None:
                created.append(notification)
        self.db.commit()
        return created

"""Use cases: export everything a user owns, and delete the account with all of it."""

from collections.abc import Callable, Iterable
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.models import ChatMessage, Conversation
from app.alerts.models import Alert
from app.auth.models import User
from app.auth.service import AuthService, CurrentUser, audit
from app.core.db import Base
from app.market.models import Security, WatchlistItem
from app.notifications.models import Notification, NotificationSettings, PushDevice
from app.portfolio.models import FxRate, Portfolio, Transaction
from app.reports.models import Report

# Columns that only link rows inside the database, and device tokens (credentials for push).
HIDDEN = {"user_id", "portfolio_id", "conversation_id", "security_id", "token", "state"}


def _value(value: object) -> object:
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, datetime | date | time):
        return value.isoformat()
    return value


def _row(row: Base, **extra: object) -> dict[str, Any]:
    columns = (c.key for c in row.__table__.columns if c.key not in HIDDEN)
    return {key: _value(getattr(row, key)) for key in columns} | extra


def _rows(rows: Iterable[Base]) -> list[dict[str, Any]]:
    return [_row(r) for r in rows]


class AccountService:
    def __init__(self, db: Session, now: Callable[[], datetime], auth: AuthService) -> None:
        self.db = db
        self.now = now
        self.auth = auth

    def export(self, user: CurrentUser) -> dict[str, Any]:
        """Everything the user owns, as JSON-ready data. Shared market data is not included."""
        db, uid = self.db, user.id
        account = db.get(User, uid)
        assert account is not None
        watchlist = db.execute(
            select(Security.symbol, WatchlistItem.created_at)
            .join(WatchlistItem, WatchlistItem.security_id == Security.id)
            .where(WatchlistItem.user_id == uid)
            .order_by(WatchlistItem.id)
        ).all()
        portfolio = db.scalar(select(Portfolio).where(Portfolio.user_id == uid))
        transactions: list[dict[str, Any]] = []
        rates: list[dict[str, Any]] = []
        if portfolio is not None:
            transactions = [
                _row(t, symbol=symbol)
                for t, symbol in db.execute(
                    select(Transaction, Security.symbol)
                    .outerjoin(Security, Security.id == Transaction.security_id)
                    .where(Transaction.portfolio_id == portfolio.id)
                    .order_by(Transaction.trade_date, Transaction.id)
                )
            ]
            rates = _rows(db.scalars(select(FxRate).where(FxRate.portfolio_id == portfolio.id)))
        conversations = [
            _row(
                c,
                messages=_rows(
                    db.scalars(
                        select(ChatMessage)
                        .where(ChatMessage.conversation_id == c.id)
                        .order_by(ChatMessage.id)
                    )
                ),
            )
            for c in db.scalars(
                select(Conversation).where(Conversation.user_id == uid).order_by(Conversation.id)
            )
        ]
        settings = db.scalar(
            select(NotificationSettings).where(NotificationSettings.user_id == uid)
        )
        self._audit("data_exported", user)
        return {
            "exported_at": _value(self.now()),
            "account": {"username": account.username, "created_at": _value(account.created_at)},
            "watchlist": [{"symbol": s, "added_at": _value(at)} for s, at in watchlist],
            "portfolio": {
                "base_currency": portfolio.base_currency if portfolio else None,
                "transactions": transactions,
                "fx_rates": rates,
            },
            "conversations": conversations,
            "alerts": _rows(
                db.scalars(select(Alert).where(Alert.user_id == uid).order_by(Alert.id))
            ),
            "notification_settings": _row(settings) if settings else None,
            "notifications": _rows(
                db.scalars(
                    select(Notification)
                    .where(Notification.user_id == uid)
                    .order_by(Notification.id)
                )
            ),
            "reports": _rows(
                db.scalars(select(Report).where(Report.user_id == uid).order_by(Report.market_date))
            ),
            "push_devices": _rows(db.scalars(select(PushDevice).where(PushDevice.user_id == uid))),
        }

    def delete(self, user: CurrentUser, password: str) -> None:
        """Delete the account and everything it owns (the database cascades from `users`)."""
        self.auth.verify(user, password)
        account = self.db.get(User, user.id)
        assert account is not None
        self.db.delete(account)
        self._audit("account_deleted", user)

    def _audit(self, event: str, user: CurrentUser) -> None:
        audit(self.db, event, self.now(), user.id, user.session_id)
        self.db.commit()

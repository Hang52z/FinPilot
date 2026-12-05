"""Use cases: the inbox, settings, push devices, and creating a notification once."""

import logging
from collections.abc import Callable
from datetime import datetime
from typing import Any

from sqlalchemy import delete, func, literal_column, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.notifications.models import Notification, NotificationSettings, PushDevice
from app.notifications.push import DEVICE_GONE, PushMessage, PushProvider, message_text
from app.notifications.schemas import (
    Category,
    DeviceIn,
    NotificationOut,
    NotificationsOut,
    SettingsIn,
    SettingsOut,
)

log = logging.getLogger(__name__)
INBOX_SIZE = 100


class NotificationService:
    def __init__(
        self, db: Session, now: Callable[[], datetime], push: PushProvider | None, user_id: int
    ) -> None:
        self.db = db
        self.now = now
        self.push = push
        self.user_id = user_id

    # Settings -------------------------------------------------------------------------------

    def preferences(self) -> NotificationSettings:
        mine = select(NotificationSettings).where(NotificationSettings.user_id == self.user_id)
        row = self.db.scalar(mine)
        if row is None:
            self.db.execute(
                insert(NotificationSettings)
                .values(user_id=self.user_id)
                .on_conflict_do_nothing(index_elements=["user_id"])
            )
            self.db.commit()
            row = self.db.scalar(mine)
            assert row is not None
        return row

    def settings(self) -> SettingsOut:
        s = self.preferences()
        return SettingsOut(
            timezone=s.timezone,
            daily_time=s.daily_time,
            language=s.language,
            report=s.report,
            price=s.price,
            risk=s.risk,
            earnings=s.earnings,
        )

    def update_settings(self, data: SettingsIn) -> SettingsOut:
        s = self.preferences()
        for name, value in data.model_dump().items():
            setattr(s, name, value)
        self.db.commit()
        return self.settings()

    # Inbox ----------------------------------------------------------------------------------

    def inbox(self) -> NotificationsOut:
        rows = self.db.scalars(
            select(Notification)
            .where(Notification.user_id == self.user_id)
            .order_by(Notification.id.desc())
            .limit(INBOX_SIZE)
        )
        unread = self.db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.user_id == self.user_id, Notification.read_at.is_(None))
        )
        return NotificationsOut(
            notifications=[
                NotificationOut(
                    id=n.id,
                    category=n.category,
                    payload=n.payload,
                    url=n.url,
                    created_at=n.created_at,
                    read=n.read_at is not None,
                )
                for n in rows
            ],
            unread=unread or 0,
        )

    def mark_read(self) -> None:
        self.db.execute(
            update(Notification)
            .where(Notification.user_id == self.user_id, Notification.read_at.is_(None))
            .values(read_at=self.now())
        )
        self.db.commit()

    # Devices --------------------------------------------------------------------------------

    def register(self, data: DeviceIn) -> bool:
        """True when the device is new. A device moves to the user who signed in on it last."""
        stmt = insert(PushDevice).values(
            user_id=self.user_id, token=data.token, platform=data.platform
        )
        inserted = self.db.scalar(
            stmt.on_conflict_do_update(
                index_elements=["token"], set_={"user_id": stmt.excluded.user_id}
            ).returning(literal_column("xmax = 0"))  # Postgres: true for an inserted row
        )
        created = bool(inserted)
        self.db.commit()
        return created

    def unregister(self, token: str) -> None:
        self.db.execute(
            delete(PushDevice).where(PushDevice.user_id == self.user_id, PushDevice.token == token)
        )
        self.db.commit()

    # Creating notifications -----------------------------------------------------------------

    def notify(
        self, category: Category, dedupe_key: str, payload: dict[str, Any], url: str
    ) -> int | None:
        """Store and push a notification once per `dedupe_key`. None when it already exists or the
        user switched its category off."""
        prefs = self.preferences()
        if not getattr(prefs, category):
            return None
        inserted = self.db.execute(
            insert(Notification)
            .values(
                user_id=self.user_id,
                dedupe_key=dedupe_key,
                category=category,
                payload=payload,
                url=url,
                created_at=self.now(),
                push_status="no_device",
            )
            .on_conflict_do_nothing(index_elements=["user_id", "dedupe_key"])
            .returning(Notification.id)
        ).scalar()
        self.db.commit()
        if inserted is None:
            return None
        self._push(inserted, payload, url, prefs.language)
        return inserted

    def _push(self, notification_id: int, payload: dict[str, Any], url: str, language: str) -> None:
        tokens = list(
            self.db.scalars(select(PushDevice.token).where(PushDevice.user_id == self.user_id))
        )
        if not tokens or self.push is None:
            return
        title, body = message_text(payload, language)
        results = self.push.send([PushMessage(t, title, body, url) for t in tokens])
        failures = [r for r in results if not r.ok]
        gone = [r.token for r in failures if r.error == DEVICE_GONE]
        if gone:
            self.db.execute(delete(PushDevice).where(PushDevice.token.in_(gone)))
        row = self.db.get(Notification, notification_id)
        assert row is not None
        if len(failures) < len(results):
            row.push_status = "sent"
        else:
            row.push_status, row.push_error = "failed", (failures[0].error or "error")[:60]
            log.warning("push failed for notification %s: %s", notification_id, row.push_error)
        self.db.commit()

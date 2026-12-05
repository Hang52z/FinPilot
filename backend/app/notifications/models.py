from datetime import datetime, time
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    Time,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Notification(Base):
    """One entry in the inbox. `payload` holds data, not text: the app and the push message build
    the words in the reader's language. `dedupe_key` makes every notification happen once, however
    often the job that creates it runs."""

    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint(
            "category IN ('report', 'price', 'risk', 'earnings')", name="ck_notifications_category"
        ),
        UniqueConstraint("user_id", "dedupe_key"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    dedupe_key: Mapped[str] = mapped_column(String(120))
    category: Mapped[str] = mapped_column(String(10))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    url: Mapped[str] = mapped_column(String(200))  # app route the notification opens
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Push delivery: no_device, sent, failed (with push_error) or off (category switched off).
    push_status: Mapped[str] = mapped_column(String(10))
    push_error: Mapped[str | None] = mapped_column(String(60))


class NotificationSettings(Base):
    """A user's choices. The daily report arrives at `daily_time` in `timezone`."""

    __tablename__ = "notification_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    timezone: Mapped[str] = mapped_column(String(60), default="Australia/Melbourne")
    daily_time: Mapped[time] = mapped_column(Time, default=time(10, 30))
    language: Mapped[str] = mapped_column(String(2), default="en")
    report: Mapped[bool] = mapped_column(Boolean, default=True)
    price: Mapped[bool] = mapped_column(Boolean, default=True)
    risk: Mapped[bool] = mapped_column(Boolean, default=True)
    earnings: Mapped[bool] = mapped_column(Boolean, default=True)


class PushDevice(Base):
    """An Expo push token registered by the app on a phone; it belongs to the user signed in there
    last."""

    __tablename__ = "push_devices"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token: Mapped[str] = mapped_column(String(200), unique=True)
    platform: Mapped[str] = mapped_column(String(10))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

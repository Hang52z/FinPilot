from datetime import datetime, time
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, field_validator

Category = Literal["report", "price", "risk", "earnings"]


class SettingsIn(BaseModel):
    timezone: str = Field(max_length=60)
    daily_time: time  # "HH:MM" in `timezone`
    language: Literal["en", "zh"]
    report: bool
    price: bool
    risk: bool
    earnings: bool

    @field_validator("timezone")
    @classmethod
    def _known_zone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("unknown time zone") from exc
        return value

    @field_validator("daily_time")
    @classmethod
    def _whole_minutes(cls, value: time) -> time:
        return value.replace(second=0, microsecond=0, tzinfo=None)


class SettingsOut(SettingsIn):
    pass


class NotificationOut(BaseModel):
    id: int
    category: Category
    payload: dict[str, Any]  # `type`: report, alert or earnings; see docs/api.md
    url: str
    created_at: datetime
    read: bool


class NotificationsOut(BaseModel):
    notifications: list[NotificationOut]  # newest first
    unread: int


class DeviceIn(BaseModel):
    token: str = Field(pattern=r"^Expo(nent)?PushToken\[[A-Za-z0-9_-]{8,180}\]$")
    platform: Literal["ios", "android"]

from collections.abc import Callable
from datetime import datetime
from functools import lru_cache
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.auth.router import User
from app.core.clock import get_clock
from app.core.config import get_settings
from app.core.db import get_db
from app.notifications.push import ExpoPush, PushProvider
from app.notifications.schemas import DeviceIn, NotificationsOut, SettingsIn, SettingsOut
from app.notifications.service import NotificationService


@lru_cache
def _http_client() -> httpx.Client:
    return httpx.Client(timeout=15.0)


def get_push() -> PushProvider:
    s = get_settings()
    token = s.expo_access_token.get_secret_value() if s.expo_access_token else None
    return ExpoPush(_http_client(), s.expo_push_url, token)


def get_service(
    db: Annotated[Session, Depends(get_db)],
    clock: Annotated[Callable[[], datetime], Depends(get_clock)],
    push: Annotated[PushProvider, Depends(get_push)],
    user: User,
) -> NotificationService:
    return NotificationService(db, clock, push, user.id)


Service = Annotated[NotificationService, Depends(get_service)]

notifications = APIRouter(prefix="/notifications", tags=["notifications"])


@notifications.get("", response_model=NotificationsOut)
def inbox(service: Service) -> NotificationsOut:
    return service.inbox()


@notifications.post("/read", status_code=status.HTTP_204_NO_CONTENT)
def mark_read(service: Service) -> None:
    service.mark_read()


@notifications.get("/settings", response_model=SettingsOut)
def get_settings_(service: Service) -> SettingsOut:
    return service.settings()


@notifications.put("/settings", response_model=SettingsOut)
def put_settings(service: Service, body: SettingsIn) -> SettingsOut:
    return service.update_settings(body)


@notifications.post("/devices", status_code=status.HTTP_201_CREATED)
def register_device(service: Service, body: DeviceIn, response: Response) -> None:
    """For the phone app's Expo push token; `200` when already registered."""
    if not service.register(body):
        response.status_code = status.HTTP_200_OK


@notifications.delete("/devices/{token}", status_code=status.HTTP_204_NO_CONTENT)
def unregister_device(service: Service, token: str) -> None:
    service.unregister(token)

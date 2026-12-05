"""The current time, as a dependency tests can replace (`app.dependency_overrides[get_clock]`)."""

from collections.abc import Callable
from datetime import UTC, datetime


def utcnow() -> datetime:
    return datetime.now(UTC)


def get_clock() -> Callable[[], datetime]:
    return utcnow

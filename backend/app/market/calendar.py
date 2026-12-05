"""NYSE trading days. Pure.

Regular holidays by the exchange's rules: a Saturday holiday is observed on Friday and a Sunday one
on Monday, except New Year's Day on a Saturday, which is not observed. Unscheduled closures (such as
national days of mourning) are not known in advance and are not included.
"""

from datetime import UTC, date, datetime, time, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

NEW_YORK = ZoneInfo("America/New_York")
DATA_READY = time(18, 0)  # end-of-day prices are complete by then (same rule as market sync)


def easter(year: int) -> date:
    """Gregorian Easter Sunday (anonymous algorithm)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    month, day = divmod(h + m - 7 * n + 114, 31)
    return date(year, month, day + 1)


def _nth(year: int, month: int, weekday: int, n: int) -> date:
    first = date(year, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))


def _last(year: int, month: int, weekday: int) -> date:
    end = date(year, month + 1, 1) - timedelta(days=1)
    return end - timedelta(days=(end.weekday() - weekday) % 7)


def _observed(day: date) -> date:
    if day.weekday() == 5:
        return day - timedelta(days=1)
    if day.weekday() == 6:
        return day + timedelta(days=1)
    return day


@lru_cache
def holidays(year: int) -> frozenset[date]:
    mon, thu = 0, 3
    days = {
        _nth(year, 1, mon, 3),  # Martin Luther King Jr. Day
        _nth(year, 2, mon, 3),  # Washington's Birthday
        easter(year) - timedelta(days=2),  # Good Friday
        _last(year, 5, mon),  # Memorial Day
        _observed(date(year, 7, 4)),  # Independence Day
        _nth(year, 9, mon, 1),  # Labor Day
        _nth(year, 11, thu, 4),  # Thanksgiving
        _observed(date(year, 12, 25)),  # Christmas
    }
    new_year = date(year, 1, 1)
    if new_year.weekday() != 5:
        days.add(_observed(new_year))
    if year >= 2022:
        days.add(_observed(date(year, 6, 19)))  # Juneteenth
    return frozenset(days)


def is_trading_day(day: date) -> bool:
    return day.weekday() < 5 and day not in holidays(day.year)


def latest_session(now: datetime) -> date:
    """The latest trading day whose closing prices are ready at `now` (UTC)."""
    local = now.astimezone(NEW_YORK)
    day = local.date()
    if local.time() < DATA_READY:
        day -= timedelta(days=1)
    while not is_trading_day(day):
        day -= timedelta(days=1)
    return day


def session_ready(day: date) -> datetime:
    return datetime.combine(day, DATA_READY, NEW_YORK).astimezone(UTC)

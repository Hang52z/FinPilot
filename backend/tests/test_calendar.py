from datetime import UTC, date, datetime

from app.market.calendar import easter, holidays, is_trading_day, latest_session, session_ready


def test_nyse_holidays_2026() -> None:
    assert sorted(holidays(2026)) == [
        date(2026, 1, 1),
        date(2026, 1, 19),  # Martin Luther King Jr. Day
        date(2026, 2, 16),  # Washington's Birthday
        date(2026, 4, 3),  # Good Friday
        date(2026, 5, 25),  # Memorial Day
        date(2026, 6, 19),  # Juneteenth
        date(2026, 7, 3),  # July 4 is a Saturday: observed on Friday
        date(2026, 9, 7),  # Labor Day
        date(2026, 11, 26),  # Thanksgiving
        date(2026, 12, 25),
    ]


def test_observance_rules() -> None:
    assert date(2021, 12, 31) not in holidays(2021)  # New Year's Day 2022 was a Saturday
    assert date(2022, 1, 1) not in holidays(2022)
    assert date(2023, 1, 2) in holidays(2023)  # a Sunday New Year's Day is observed on Monday
    assert date(2021, 6, 18) not in holidays(2021)  # Juneteenth from 2022
    assert date(2022, 12, 26) in holidays(2022)  # Christmas on a Sunday
    assert [easter(y) for y in (2024, 2025, 2026)] == [
        date(2024, 3, 31),
        date(2025, 4, 20),
        date(2026, 4, 5),
    ]


def test_latest_session_waits_for_the_close_data() -> None:
    def at(year: int, month: int, day: int, hour: int, minute: int) -> date:
        return latest_session(datetime(year, month, day, hour, minute, tzinfo=UTC))

    assert at(2026, 11, 25, 22, 59) == date(2026, 11, 24)  # 17:59 in New York
    assert at(2026, 11, 25, 23, 0) == date(2026, 11, 25)  # 18:00
    assert at(2026, 11, 27, 12, 0) == date(2026, 11, 25)  # Thanksgiving is skipped
    assert at(2026, 12, 6, 12, 0) == date(2026, 12, 4)  # Sunday: Friday's session
    assert at(2026, 12, 8, 0, 0) == date(2026, 12, 7)
    assert is_trading_day(date(2026, 12, 4)) and not is_trading_day(date(2026, 12, 5))
    assert session_ready(date(2026, 7, 2)) == datetime(2026, 7, 2, 22, 0, tzinfo=UTC)  # EDT

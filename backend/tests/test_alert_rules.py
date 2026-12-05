from datetime import date
from decimal import Decimal

from app.alerts.rules import Filing, Observation, category, check, cooled

D = Decimal
DAY = date(2026, 11, 25)


def obs(**fields: object) -> Observation:
    return Observation(day=DAY, **fields)  # type: ignore[arg-type]


def test_price_alerts_fire_on_a_crossing() -> None:
    up = obs(close=D(151), previous_close=D(149))
    assert check("price_above", D(150), {}, up).fired
    assert check("price_above", D(151), {}, up).fired  # reaching it counts
    assert not check("price_above", D(150), {}, obs(close=D(152), previous_close=D(151))).fired
    assert not check("price_below", D(150), {}, up).fired
    assert check("price_below", D(150), {}, obs(close=D(149), previous_close=D(151))).fired
    assert not check("price_above", D(150), {}, obs(close=D(151))).fired  # no previous close


def test_daily_moves_fire_each_day_in_either_direction() -> None:
    assert check("change_pct", D(5), {}, obs(change_pct=D("-5.20"))).fired
    assert check("change_pct", D(5), {}, obs(change_pct=D("5"))).fired
    assert not check("change_pct", D(5), {}, obs(change_pct=D("4.99"))).fired


def test_risk_alerts_fire_when_rising_to_the_threshold() -> None:
    first = check("volatility", D(60), {}, obs(volatility=D(65)))
    assert first.fired and first.state == {"last": "65"}
    # Still above: does not fire again until it has fallen back below.
    again = check("volatility", D(60), first.state, obs(volatility=D(70)))
    assert not again.fired
    fell = check("volatility", D(60), again.state, obs(volatility=D(55)))
    assert not fell.fired and fell.state == {"last": "55"}
    assert check("volatility", D(60), fell.state, obs(volatility=D(61))).fired
    assert check("concentration", D(25), {}, obs(concentration=D("25.00"))).fired
    missing = check("downside", D(10), {"last": "5"}, obs())
    assert not missing.fired and missing.state == {"last": "5"}


def test_earnings_alerts_fire_for_new_reports() -> None:
    def filing(form: str, filed: date, items: tuple[str, ...] = ()) -> Filing:
        return Filing(f"acc-{form}-{filed}", form, filed, items, "https://sec.gov/x")

    old = filing("10-Q", date(2026, 8, 26))
    news = filing("8-K", date(2026, 11, 20), ("5.02",))  # not an earnings release
    release = filing("8-K", date(2026, 11, 19), ("2.02", "9.01"))
    state = {"seen": "2026-11-01"}

    result = check("earnings", None, state, obs(filings=(old, news, release)))
    assert result.fired and result.filing == release
    assert result.state == {"seen": "2026-11-19"}
    assert not check("earnings", None, result.state, obs(filings=(old, news, release))).fired
    # Without a starting point, only filings after the market day count.
    assert not check("earnings", None, {}, obs(filings=(release,))).fired


def test_cooldown_and_categories() -> None:
    assert cooled(None, DAY, 1)
    assert not cooled(DAY, DAY, 1)
    assert cooled(date(2026, 11, 24), DAY, 1)
    assert not cooled(date(2026, 11, 22), DAY, 7)
    assert [category(k) for k in ("price_below", "drawdown", "earnings")] == [
        "price",
        "risk",
        "earnings",
    ]

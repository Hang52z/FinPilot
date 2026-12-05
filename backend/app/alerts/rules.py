"""When an alert fires. Pure.

Price alerts fire when the close crosses the threshold (yesterday on one side, today on the other),
so a price that stays beyond it does not fire every day. A daily move fires each day it is large
enough. Risk alerts fire when the measure rises to the threshold from below; it must fall back under
it before firing again. Earnings alerts fire for a periodic report (10-K, 10-Q) or an earnings 8-K
(item 2.02) filed after the last one seen. A cooldown in days applies on top of all of these.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Literal

PRICE = ("price_above", "price_below", "change_pct")
RISK = ("volatility", "drawdown", "downside", "concentration")
KINDS = (*PRICE, *RISK, "earnings")
Kind = Literal[
    "price_above",
    "price_below",
    "change_pct",
    "volatility",
    "drawdown",
    "downside",
    "concentration",
    "earnings",
]
PERIODIC = ("10-K", "10-Q")
EARNINGS_ITEM = "2.02"  # Results of Operations and Financial Condition


def category(kind: str) -> Literal["price", "risk", "earnings"]:
    if kind in PRICE:
        return "price"
    return "risk" if kind in RISK else "earnings"


@dataclass(frozen=True)
class Filing:
    accession: str
    form: str
    filed: date
    items: tuple[str, ...]
    url: str


@dataclass(frozen=True)
class Observation:
    """What is known about a stock (or the portfolio) on a market day. None: not available."""

    day: date
    close: Decimal | None = None
    previous_close: Decimal | None = None
    change_pct: Decimal | None = None
    volatility: Decimal | None = None  # 21-day, annualised, percent
    drawdown: Decimal | None = None  # percent below the highest close
    downside: Decimal | None = None  # percent: 30-day probability of a 10% fall
    concentration: Decimal | None = None  # percent: the largest holding's weight
    largest: str | None = None  # its symbol
    filings: tuple[Filing, ...] = ()
    # Of the latest reported period, for earnings alerts: percent versus a year earlier.
    revenue_growth: Decimal | None = None
    earnings_growth: Decimal | None = None


@dataclass(frozen=True)
class Check:
    fired: bool
    value: Decimal | None
    state: dict[str, Any]
    filing: Filing | None = None


def _risk_value(kind: str, obs: Observation) -> Decimal | None:
    return {
        "volatility": obs.volatility,
        "drawdown": obs.drawdown,
        "downside": obs.downside,
        "concentration": obs.concentration,
    }[kind]


def check(kind: str, threshold: Decimal | None, state: dict[str, Any], obs: Observation) -> Check:
    if kind == "earnings":
        seen = date.fromisoformat(state.get("seen", obs.day.isoformat()))
        new = [
            f
            for f in obs.filings
            if f.filed > seen
            and (f.form in PERIODIC or (f.form == "8-K" and EARNINGS_ITEM in f.items))
        ]
        if not new:
            return Check(False, None, {"seen": seen.isoformat()})
        latest = max(new, key=lambda f: (f.filed, f.accession))
        return Check(True, None, {"seen": latest.filed.isoformat()}, latest)

    assert threshold is not None
    if kind in ("price_above", "price_below"):
        close, previous = obs.close, obs.previous_close
        if close is None or previous is None:
            return Check(False, close, state)
        if kind == "price_above":
            fired = previous < threshold <= close
        else:
            fired = previous > threshold >= close
        return Check(fired, close, state)
    if kind == "change_pct":
        move = obs.change_pct
        return Check(move is not None and abs(move) >= threshold, move, state)

    value = _risk_value(kind, obs)
    if value is None:
        return Check(False, None, state)
    last = state.get("last")
    below_before = last is None or Decimal(last) < threshold
    return Check(value >= threshold and below_before, value, {"last": format(value, "f")})


def cooled(last_fired: date | None, day: date, cooldown_days: int) -> bool:
    return last_fired is None or (day - last_fired).days >= cooldown_days

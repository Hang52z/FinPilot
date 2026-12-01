"""Relative valuation: a company's own historical multiples and its peers'. Pure functions.

A historical multiple uses only what was known then: the close on the fiscal year end and the
share count from the annual report, both as traded (not adjusted for later splits).
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from statistics import median

from app.fundamentals.metrics import Period, latest_shares, split_factor
from app.fundamentals.provider import Fact

HISTORY_YEARS = 10


@dataclass(frozen=True)
class YearMultiple:
    fiscal_year: int
    end: date
    price: Decimal | None
    market_cap: Decimal | None
    pe: Decimal | None
    price_to_fcf: Decimal | None


@dataclass(frozen=True)
class MultipleRange:
    median: Decimal
    low: Decimal
    high: Decimal


def multiple(market_cap: Decimal | None, earnings: Decimal | None) -> Decimal | None:
    """Market cap over earnings; None when earnings are not positive (not meaningful)."""
    if market_cap is None or earnings is None or earnings <= 0:
        return None
    return market_cap / earnings


def _amount(period: Period, metric: str) -> Decimal | None:
    value = period.values.get(metric)
    return value.value if value else None


def year_multiples(
    annual: Sequence[Period],
    facts: Iterable[Fact],
    closes: Mapping[date, tuple[date, Decimal]],
    splits: Sequence[tuple[date, Decimal]],
) -> list[YearMultiple]:
    """P/E and P/FCF at each of the last HISTORY_YEARS fiscal year ends, oldest first.

    `closes` maps a period end to the last close on or before it. Shares are the latest count
    known when the annual report was filed, moved to the close date across any split between.
    """
    rows = list(facts)
    out: list[YearMultiple] = []
    for period in annual[-HISTORY_YEARS:]:
        close = closes.get(period.end)
        shares = latest_shares(f for f in rows if f.filed <= period.filed)
        market_cap = None
        if close is not None and shares is not None:
            (close_date, price), (shares_date, count) = close, shares
            market_cap = price * count.value * split_factor(splits, shares_date, close_date)
        out.append(
            YearMultiple(
                fiscal_year=period.fiscal_year,
                end=period.end,
                price=close[1] if close else None,
                market_cap=market_cap,
                pe=multiple(market_cap, _amount(period, "net_income")),
                price_to_fcf=multiple(market_cap, _amount(period, "free_cash_flow")),
            )
        )
    return out


def multiple_range(values: Iterable[Decimal | None]) -> MultipleRange | None:
    present = [v for v in values if v is not None]
    if not present:
        return None
    return MultipleRange(median(present), min(present), max(present))


def implied_per_share(
    multiple_: Decimal | None, earnings: Decimal | None, shares: Decimal | None
) -> Decimal | None:
    """Price per share at which the company would trade at `multiple_` of its earnings."""
    if multiple_ is None or earnings is None or earnings <= 0 or not shares:
        return None
    return multiple_ * earnings / shares

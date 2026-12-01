"""Relative valuation: historical multiples use only what was known at each fiscal year end."""

from datetime import date
from decimal import Decimal

from app.fundamentals.metrics import Period, Value, split_factor
from app.fundamentals.provider import Fact
from app.valuation.relative import (
    HISTORY_YEARS,
    implied_per_share,
    multiple,
    multiple_range,
    year_multiples,
)

D = Decimal


def period(year: int, net_income: int | None, fcf: int | None = None) -> Period:
    values = {}
    if net_income is not None:
        values["net_income"] = Value(D(net_income), "NetIncomeLoss", f"a-{year}")
    if fcf is not None:
        values["free_cash_flow"] = Value(D(fcf), "A - B", f"a-{year}", derived=True)
    return Period(
        start=date(year - 1, 1, 1),
        end=date(year - 1, 12, 31),
        fiscal_year=year - 1,
        fiscal_period="FY",
        filed=date(year, 2, 20),
        form="10-K",
        accession=f"a-{year}",
        values=values,
    )


def shares(count: int, on: date, filed: date) -> Fact:
    return Fact(
        "EntityCommonStockSharesOutstanding",
        "shares",
        None,
        on,
        D(count),
        f"s-{on}",
        "10-K",
        filed,
        on.year,
        "FY",
    )


def test_multiples_use_the_close_and_share_count_known_then() -> None:
    periods = [period(2024, 50, 40), period(2025, 100, 80)]
    facts = [
        shares(10, date(2024, 2, 10), date(2024, 2, 20)),
        shares(12, date(2025, 2, 10), date(2025, 2, 20)),
    ]
    closes = {
        date(2023, 12, 31): (date(2023, 12, 29), D(100)),
        date(2024, 12, 31): (date(2024, 12, 31), D(200)),
    }

    first, second = year_multiples(periods, facts, closes, [])

    assert (first.price, first.market_cap, first.pe, first.price_to_fcf) == (
        D(100),
        D(1000),
        D(20),
        D(25),
    )
    # The later count was not filed yet at the first year end, so it is not used there.
    assert (second.market_cap, second.pe) == (D(2400), D(24))


def test_splits_between_share_count_and_close_are_applied() -> None:
    periods = [period(2025, 100)]
    # Shares counted after the year end, with a 2-for-1 split in between: 20 shares on the count
    # date were 10 shares at the year-end close.
    facts = [shares(20, date(2025, 2, 10), date(2025, 2, 20))]
    closes = {date(2024, 12, 31): (date(2024, 12, 31), D(50))}
    splits = [(date(2025, 1, 15), D(2))]

    (row,) = year_multiples(periods, facts, closes, splits)

    assert row.market_cap == 500


def test_missing_inputs_leave_the_multiple_empty() -> None:
    periods = [period(2024, None), period(2025, -10, 5)]
    facts = [shares(10, date(2024, 2, 10), date(2024, 2, 20))]
    closes = {date(2024, 12, 31): (date(2024, 12, 31), D(10))}

    first, second = year_multiples(periods, facts, closes, [])

    assert (first.price, first.market_cap, first.pe) == (None, None, None)  # no close stored
    assert second.pe is None  # a loss has no meaningful P/E
    assert second.price_to_fcf == 20


def test_history_is_limited_to_recent_years() -> None:
    periods = [period(y, 1) for y in range(2000, 2026)]
    assert len(year_multiples(periods, [], {}, [])) == HISTORY_YEARS


def test_split_factor_goes_both_ways() -> None:
    splits = [(date(2024, 6, 10), D(10))]
    assert split_factor(splits, date(2024, 1, 1), date(2024, 12, 31)) == 10
    assert split_factor(splits, date(2024, 12, 31), date(2024, 1, 1)) == D("0.1")
    assert split_factor(splits, date(2024, 6, 10), date(2024, 12, 31)) == 1  # already in effect


def test_range_and_implied_value() -> None:
    r = multiple_range([D(10), None, D(30), D(20)])
    assert r is not None
    assert (r.median, r.low, r.high) == (D(20), D(10), D(30))
    assert multiple_range([None]) is None
    # 20 times earnings of 50 over 10 shares.
    assert implied_per_share(D(20), D(50), D(10)) == 100
    assert implied_per_share(D(20), D(-50), D(10)) is None
    assert multiple(D(100), D(0)) is None

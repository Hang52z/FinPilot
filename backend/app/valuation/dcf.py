"""Discounted cash flow and reverse DCF. Pure functions, no I/O, no rounding.

Model (three stages):
1. Free cash flow grows at `growth` for `high_growth_years`.
2. Growth fades linearly to `terminal_growth` over `fade_years`.
3. Growth stays at `terminal_growth` forever (Gordon growth terminal value).

Cash flows arrive at the end of each year and are discounted at `discount_rate`.
Rates are fractions (0.09 = 9%). The same inputs always give the same result.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from decimal import Decimal

ONE = Decimal(1)

# Reverse DCF searches growth in this range; it matches the API's allowed growth.
IMPLIED_GROWTH_RANGE = (Decimal("-0.5"), Decimal("1"))
BISECTION_STEPS = 50


@dataclass(frozen=True)
class Assumptions:
    growth: Decimal
    high_growth_years: int
    fade_years: int
    discount_rate: Decimal
    terminal_growth: Decimal


@dataclass(frozen=True)
class Year:
    year: int
    growth: Decimal
    cash_flow: Decimal
    present_value: Decimal


@dataclass(frozen=True)
class Dcf:
    years: list[Year]
    terminal_value: Decimal
    terminal_present_value: Decimal
    enterprise_value: Decimal
    equity_value: Decimal
    per_share: Decimal


def check(a: Assumptions) -> None:
    """The mathematical constraints. Raises ValueError when the model is undefined."""
    if a.discount_rate <= 0:
        raise ValueError("discount rate must be positive")
    if a.terminal_growth >= a.discount_rate:
        raise ValueError("terminal growth must be below the discount rate")
    if a.high_growth_years < 1 or a.fade_years < 0:
        raise ValueError("at least one high-growth year is required")
    if a.growth <= -1:
        raise ValueError("growth must be above -100%")


def growth_path(a: Assumptions) -> list[Decimal]:
    """Growth rate for each projected year: constant, then a linear fade to terminal growth."""
    fade = [
        a.growth - (a.growth - a.terminal_growth) * k / a.fade_years
        for k in range(1, a.fade_years + 1)
    ]
    return [a.growth] * a.high_growth_years + fade


def dcf(base_cash_flow: Decimal, net_cash: Decimal, shares: Decimal, a: Assumptions) -> Dcf:
    """Value per share from the latest annual free cash flow.

    Equity value = enterprise value + net cash (cash minus debt).
    """
    check(a)
    if shares <= 0:
        raise ValueError("shares must be positive")
    years: list[Year] = []
    cash_flow, discount = base_cash_flow, ONE
    for i, g in enumerate(growth_path(a), start=1):
        cash_flow *= ONE + g
        discount *= ONE + a.discount_rate
        years.append(Year(i, g, cash_flow, cash_flow / discount))
    terminal = cash_flow * (ONE + a.terminal_growth) / (a.discount_rate - a.terminal_growth)
    terminal_pv = terminal / discount
    enterprise = sum((y.present_value for y in years), Decimal(0)) + terminal_pv
    equity = enterprise + net_cash
    return Dcf(years, terminal, terminal_pv, enterprise, equity, equity / shares)


def implied_growth(
    base_cash_flow: Decimal, net_cash: Decimal, shares: Decimal, price: Decimal, a: Assumptions
) -> Decimal | None:
    """Reverse DCF: the high-growth rate at which the value per share equals the price.

    Every other assumption stays as given. Value rises with growth when the base cash flow is
    positive, so bisection finds the single solution. None when the cash flow is not positive or
    the price needs growth outside IMPLIED_GROWTH_RANGE.
    """
    check(a)
    if base_cash_flow <= 0:
        return None

    def value(g: Decimal) -> Decimal:
        return dcf(base_cash_flow, net_cash, shares, replace(a, growth=g)).per_share

    low, high = IMPLIED_GROWTH_RANGE
    if not value(low) <= price <= value(high):
        return None
    for _ in range(BISECTION_STEPS):
        mid = (low + high) / 2
        if value(mid) < price:
            low = mid
        else:
            high = mid
    return (low + high) / 2


def sensitivity(
    base_cash_flow: Decimal,
    net_cash: Decimal,
    shares: Decimal,
    a: Assumptions,
    rates: Sequence[Decimal],
    terminal_growths: Sequence[Decimal],
) -> list[list[Decimal | None]]:
    """Value per share for each terminal growth (rows) and discount rate (columns).

    Cells where the model is undefined (terminal growth not below the rate) are None.
    """
    rows: list[list[Decimal | None]] = []
    for g in terminal_growths:
        row: list[Decimal | None] = []
        for r in rates:
            cell = replace(a, discount_rate=r, terminal_growth=g)
            try:
                row.append(dcf(base_cash_flow, net_cash, shares, cell).per_share)
            except ValueError:
                row.append(None)
        rows.append(row)
    return rows


def cagr(first: Decimal, last: Decimal, years: int) -> Decimal | None:
    """Compound annual growth rate; None unless both values are positive."""
    if first <= 0 or last <= 0 or years < 1:
        return None
    return (last / first) ** (ONE / years) - ONE

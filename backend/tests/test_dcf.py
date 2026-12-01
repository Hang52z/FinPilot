"""DCF and reverse DCF math, checked against values worked out by hand."""

from dataclasses import replace
from decimal import Decimal

import pytest

from app.valuation.dcf import (
    Assumptions,
    cagr,
    dcf,
    growth_path,
    implied_growth,
    sensitivity,
)

D = Decimal
# 10% growth for two years, no fade, 10% discount rate, 2% terminal growth.
SIMPLE = Assumptions(
    growth=D("0.10"),
    high_growth_years=2,
    fade_years=0,
    discount_rate=D("0.10"),
    terminal_growth=D("0.02"),
)


def test_value_by_hand() -> None:
    result = dcf(D(100), D(0), D(1), SIMPLE)

    # Cash flows 110 and 121, each worth 100 today at 10%.
    assert [(y.cash_flow, y.present_value) for y in result.years] == [
        (D(110), D(100)),
        (D(121), D(100)),
    ]
    # Terminal value 121 x 1.02 / (0.10 - 0.02) = 1542.75, worth 1542.75 / 1.21 = 1275 today.
    assert result.terminal_value == D("1542.75")
    assert result.terminal_present_value == 1275
    assert result.enterprise_value == 1475
    assert result.per_share == 1475


def test_net_cash_and_shares() -> None:
    result = dcf(D(100), D(-475), D(4), SIMPLE)

    assert result.equity_value == 1000  # enterprise value 1475 minus 475 net debt
    assert result.per_share == 250


def test_growth_fades_linearly_to_terminal_growth() -> None:
    a = replace(SIMPLE, high_growth_years=1, fade_years=2)
    assert growth_path(a) == [D("0.10"), D("0.06"), D("0.02")]


def test_same_inputs_give_the_same_result() -> None:
    assert dcf(D(100), D(5), D(3), SIMPLE) == dcf(D(100), D(5), D(3), SIMPLE)


@pytest.mark.parametrize(
    "change",
    [
        {"terminal_growth": D("0.10")},  # equal to the discount rate
        {"terminal_growth": D("0.12")},  # above it: negative terminal value
        {"discount_rate": D(0)},
        {"high_growth_years": 0},
        {"growth": D(-1)},
    ],
)
def test_undefined_models_are_rejected(change: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        dcf(D(100), D(0), D(1), replace(SIMPLE, **change))  # type: ignore[arg-type]


def test_shares_must_be_positive() -> None:
    with pytest.raises(ValueError):
        dcf(D(100), D(0), D(0), SIMPLE)


def test_higher_growth_or_lower_discount_rate_is_worth_more() -> None:
    base = dcf(D(100), D(0), D(1), SIMPLE).per_share
    assert dcf(D(100), D(0), D(1), replace(SIMPLE, growth=D("0.2"))).per_share > base
    assert dcf(D(100), D(0), D(1), replace(SIMPLE, discount_rate=D("0.09"))).per_share > base


# Reverse DCF ---------------------------------------------------------------------------------


def test_implied_growth_recovers_the_growth_behind_a_price() -> None:
    price = dcf(D(100), D(50), D(2), SIMPLE).per_share

    implied = implied_growth(D(100), D(50), D(2), price, SIMPLE)

    assert implied is not None
    assert abs(implied - D("0.10")) < D("0.000001")


def test_implied_growth_outside_the_search_range_is_none() -> None:
    assert implied_growth(D(100), D(0), D(1), D(10**9), SIMPLE) is None
    assert implied_growth(D(100), D(0), D(1), D(1), SIMPLE) is None


def test_implied_growth_needs_positive_cash_flow() -> None:
    assert implied_growth(D(-100), D(0), D(1), D(100), SIMPLE) is None


# Sensitivity ---------------------------------------------------------------------------------


def test_sensitivity_rows_are_terminal_growth_and_columns_discount_rates() -> None:
    rates = [D("0.02"), D("0.10")]
    terminals = [D("0.02"), D("0.03")]

    table = sensitivity(D(100), D(0), D(1), SIMPLE, rates, terminals)

    assert table[0][1] == dcf(D(100), D(0), D(1), SIMPLE).per_share
    # A rate not above terminal growth has no value.
    assert table[0][0] is None
    assert table[1][0] is None
    cell = table[1][1]
    base = table[0][1]
    assert cell is not None and base is not None and cell > base


# Historical growth ---------------------------------------------------------------------------


def test_cagr() -> None:
    result = cagr(D(100), D("133.1"), 3)
    assert result is not None
    assert abs(result - D("0.1")) < D("1e-20")
    assert cagr(D(0), D(100), 3) is None
    assert cagr(D(100), D(-1), 3) is None

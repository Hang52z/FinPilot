from datetime import date
from decimal import Decimal

import numpy as np
import pytest

from app.forecast.returns import TRADING_DAYS
from app.portfolio.ledger import Entry, InsufficientShares, Split, replay
from app.portfolio.risk import MIN_OBSERVATIONS, concentration, portfolio_risk
from app.portfolio.scenario import Inputs, simulate

D = Decimal


def day(n: int) -> date:
    return date(2026, 1, n)


# Ledger --------------------------------------------------------------------------------------


def test_average_cost_realized_gains_and_cash_in_both_currencies() -> None:
    book = replay(
        [
            Entry(1, "deposit", day(2), amount=D(10000)),
            Entry(2, "buy", day(5), "NVDA", D(10), D(100), D(5), fx_rate=D("1.5")),
            Entry(3, "buy", day(6), "NVDA", D(10), D(120), D(5), fx_rate=D("1.6")),
            Entry(4, "sell", day(7), "NVDA", D(5), D(130), D(5), fx_rate=D("1.4")),
        ]
    )
    p = book.positions["NVDA"]

    assert p.quantity == 15
    assert p.average_cost == D("110.5")  # (1005 + 1205) / 20, unchanged by the sale
    assert p.cost == D("1657.5")
    assert p.cost_base == D("2576.625")  # (1507.5 + 1928) * 3/4
    assert p.realized == D("92.5")  # 645 received - 552.5 cost
    assert p.realized_base == D("44.125")  # 645 * 1.4 - 858.875: the US dollar fell
    assert book.cash == D("7467.5")  # 10000 - 1507.5 - 1928 + 903
    assert book.deposited == 10000


def test_order_is_by_date_then_entry() -> None:
    book = replay(
        [
            Entry(2, "sell", day(6), "NVDA", D(10), D(110)),
            Entry(1, "buy", day(5), "NVDA", D(10), D(100)),
        ]
    )

    assert book.open_positions == []
    assert book.positions["NVDA"].realized == 100
    assert book.positions["NVDA"].cost == 0


def test_selling_more_than_held_is_refused() -> None:
    with pytest.raises(InsufficientShares):
        replay([Entry(1, "sell", day(5), "NVDA", D(1), D(100))])
    with pytest.raises(InsufficientShares):
        replay(
            [
                Entry(1, "buy", day(5), "NVDA", D(10), D(100)),
                Entry(2, "sell", day(4), "NVDA", D(10), D(100)),  # before the purchase
            ]
        )


def test_splits_change_the_share_count_not_the_cost() -> None:
    splits = [
        Split("NVDA", day(10), D(4)),
        Split("NVDA", day(20), D(10)),
        Split("AMD", day(9), D(2)),
    ]
    book = replay(
        [
            Entry(1, "buy", day(5), "NVDA", D(10), D(100)),
            Entry(2, "buy", day(10), "NVDA", D(4), D(25)),  # on the split day: after the split
            Entry(3, "sell", day(12), "NVDA", D(24), D(30)),
        ],
        splits,
    )
    p = book.positions["NVDA"]

    assert p.quantity == 200  # (10 * 4 + 4 - 24) * 10
    assert p.cost.quantize(D("0.0001")) == 500  # 1100 * 20/44
    assert p.average_cost is not None and p.average_cost.quantize(D("0.0001")) == D("2.5")
    assert "AMD" not in book.positions


def test_cash_movements() -> None:
    book = replay(
        [Entry(1, "deposit", day(1), amount=D(500)), Entry(2, "withdrawal", day(2), amount=D(800))]
    )

    assert (book.cash, book.deposited) == (D(-300), D(-300))


# Risk ----------------------------------------------------------------------------------------


def path(returns: list[float]) -> np.ndarray:
    return 100 * np.cumprod([1.0, *(1 + r for r in returns)])


def test_risk_of_held_weights_with_cash() -> None:
    a = [0.01, -0.02, 0.015, -0.005] * 20
    b = [-0.01, 0.01, 0.0, 0.02] * 20
    closes = np.column_stack([path(a), path(b)])
    weights = np.array([0.3, 0.2])  # half in cash

    r = portfolio_risk(closes, weights)

    assert r is not None
    daily = 0.3 * np.array(a) + 0.2 * np.array(b)
    assert r.observations == 80
    assert r.volatility == pytest.approx(daily.std(ddof=1) * np.sqrt(TRADING_DAYS))
    assert r.var == pytest.approx(-np.quantile(daily, 0.05))
    assert r.cvar == pytest.approx(-np.sort(daily)[:4].mean())
    wealth = np.concatenate(([1.0], np.cumprod(1 + daily)))
    assert r.max_drawdown == pytest.approx(max(1 - wealth / np.maximum.accumulate(wealth)))


def test_risk_needs_enough_common_closes() -> None:
    closes = path([0.01] * (MIN_OBSERVATIONS - 1))[:, None]

    assert portfolio_risk(closes, np.array([1.0])) is None


def test_concentration() -> None:
    even = concentration(np.array([0.25, 0.25]))
    single = concentration(np.array([0.6]))

    assert even is not None and single is not None
    assert even.largest == 0.25
    assert even.effective_holdings == pytest.approx(2.0)
    assert single.largest == 0.6
    assert single.effective_holdings == pytest.approx(1.0)
    assert concentration(np.array([])) is None


# Scenario ------------------------------------------------------------------------------------


def inputs(**changes: object) -> Inputs:
    values: dict[str, object] = dict(
        price=D(100),
        budget=D(10000),
        shares=D(10),
        average_cost=D(120),
        cash=D(5000),
        steps=((D(90), D(2000)), (D(70), D(2000)), (D(80), D(2000))),
        max_exposure=D(50),
        min_cash=D(1000),
    )
    values.update(changes)
    return Inputs(**values)  # type: ignore[arg-type]


def test_plan_buys_at_each_target_within_cash_and_reserve() -> None:
    result = simulate(inputs())
    s90, s80, s70 = result.steps

    assert [s.price for s in result.steps] == [90, 80, 70]  # highest first
    assert (s90.invested, s90.limited_by, s90.after.cash) == (D(2000), None, D(3000))
    assert s90.after.shares == 10 + D(2000) / 90
    assert s90.after.cost == 3200
    assert (s80.invested, s80.after.cash) == (D(2000), D(1000))
    assert (s70.invested, s70.limited_by) == (D(0), "cash")  # the reserve is reached
    assert s70.after == s80.after


def test_exposure_limit() -> None:
    s90 = simulate(inputs(max_exposure=D(20))).steps[0]

    assert (s90.invested, s90.limited_by) == (D(1100), "exposure")  # 2000 cap - 10 * 90 held
    assert s90.exposure == 20


def test_levels_compare_hold_plan_and_now() -> None:
    levels = simulate(inputs()).levels
    at = {level.price: level for level in levels}

    assert [level.price for level in levels] == [100, 90, 80, 70, 35]  # 35: half the lowest
    assert at[D(80)].change == -20
    eighty = at[D(80)].outcomes
    assert eighty["hold"].gain == -400  # 10 * 80 - 1200
    assert eighty["plan"].shares == 10 + D(2000) / 90 + 25
    assert eighty["plan"].gain == eighty["plan"].shares * 80 - 5200
    # Now: 6000 planned, but only 4000 above the reserve, bought at 100.
    assert (eighty["now"].shares, eighty["now"].cash) == (D(50), D(1000))
    assert eighty["now"].gain == -1200
    assert at[D(100)].outcomes["plan"].shares == 10  # nothing bought before the first target


def test_scenario_without_a_position() -> None:
    result = simulate(inputs(shares=D(0), average_cost=D(0), max_exposure=D(100), min_cash=D(0)))

    assert result.levels[0].outcomes["hold"].average_cost is None
    assert result.levels[0].outcomes["hold"].gain == 0
    assert sum(s.invested for s in result.steps) == 5000  # all the cash

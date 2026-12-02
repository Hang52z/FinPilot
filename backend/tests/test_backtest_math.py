import math
from datetime import date, timedelta

import numpy as np
import pytest

from app.forecast import scoring, walkforward
from app.forecast.fitting import MIN_RETURNS
from app.forecast.scoring import Score, better, crps, metrics, score, select, validated
from app.forecast.simulation import ModelName
from app.strategies import backtest as bt
from tests.conftest import weekdays


def closes(n: int, seed: int = 1, drift: float = 0.0004, vol: float = 0.02) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return np.asarray(100 * np.exp(np.cumsum(rng.normal(drift, vol, n))), dtype=np.float64)


def s(day: int, realised: float, crps_: float = 1.0, *, p50: float = 0.0) -> Score:
    origin = date(2020, 1, 1) + timedelta(days=day)
    return Score(origin, origin + timedelta(days=7), realised, -10, -5, p50, 5, 10, 0.5, crps_)


# Scoring


def test_crps_of_a_point_forecast_is_the_absolute_error() -> None:
    assert crps(np.array([3.0, 3.0]), 1.0) == pytest.approx(2.0)


def test_crps_of_a_standard_normal_matches_the_closed_form() -> None:
    sample = np.random.default_rng(0).standard_normal(200_000)
    # CRPS(N(0,1), 0) = 2φ(0) - 1/√π
    expected = 2 / math.sqrt(2 * math.pi) - 1 / math.sqrt(math.pi)
    assert crps(sample, 0.0) == pytest.approx(expected, abs=0.005)


def test_score_converts_log_returns_to_percent() -> None:
    sample = np.log1p(np.linspace(-0.2, 0.2, 401))
    x = score(date(2020, 1, 1), date(2020, 1, 10), sample, math.log(1.05))
    assert x.realised == pytest.approx(5.0)
    assert x.p50 == pytest.approx(0.0, abs=1e-9)
    assert x.p5 == pytest.approx(-18.0)
    assert x.p_loss == pytest.approx(200 / 401)


def test_metrics() -> None:
    scores = [s(0, 3.0, p50=1.0), s(1, -7.0, p50=1.0), s(2, 12.0, p50=1.0)]
    m = metrics(scores, directional=True)
    assert m is not None
    assert m.count == 3
    assert m.mae == pytest.approx((2 + 8 + 11) / 3)
    assert m.rmse == pytest.approx(math.sqrt((4 + 64 + 121) / 3))
    assert m.coverage_50 == pytest.approx(1 / 3)  # only 3 is inside -5..5
    assert m.coverage_90 == pytest.approx(2 / 3)  # 12 is outside -10..10
    assert m.brier == pytest.approx(0.25)
    assert m.directional_accuracy == pytest.approx(2 / 3)
    assert metrics(scores, directional=False).directional_accuracy is None  # type: ignore[union-attr]
    assert metrics([], directional=True) is None


def test_a_more_complex_model_is_chosen_only_when_clearly_better() -> None:
    rng = np.random.default_rng(0)
    base = [s(i, 0, 2.0 + rng.normal(0, 0.1)) for i in range(40)]
    same = [s(i, 0, x.crps + rng.normal(0, 0.1)) for i, x in enumerate(base)]
    clearly = [s(i, 0, x.crps - 0.5) for i, x in enumerate(base)]

    assert not better(same, base, horizon=7, step=21)
    assert better(clearly, base, horizon=7, step=21)
    # Overlapping 180-day forecasts are fewer independent outcomes: harder to prove better.
    assert not better(clearly[:4], base[:4], horizon=180, step=21)
    by_model: dict[ModelName, list[Score]] = {
        "random_walk": base,
        "gbm": same,
        "bootstrap": same,
        "garch": clearly,
    }
    assert select(by_model, 7, 21) == "garch"
    assert select({**by_model, "garch": same}, 7, 21) == "random_walk"


def test_validation_needs_calibration_enough_outcomes_and_no_worse_than_the_baseline() -> None:
    inside = [s(i, 0.0) for i in range(18)] + [s(18, 50.0), s(19, -50.0)]  # 90% inside
    worse = [s(i, x.realised, 2.0) for i, x in enumerate(inside)]
    miscalibrated = [s(i, 50.0) for i in range(20)]

    assert validated(inside, inside, horizon=7, step=21)
    assert not validated(worse, inside, horizon=7, step=21)
    assert not validated(miscalibrated, miscalibrated, horizon=7, step=21)
    assert not validated(inside[:9], inside[:9], horizon=7, step=21)  # too few
    assert not validated(inside, inside, horizon=180, step=21)  # 20 overlapping ≈ 2.3 independent


# Walk-forward


def test_walk_forward_uses_only_data_up_to_each_origin() -> None:
    n = 420
    dates, c = weekdays(date(2023, 1, 2), n), closes(n)
    full = walkforward.walk_forward(dates, c, (7, 30), seed=5)
    cut = walkforward.walk_forward(dates[:360], c[:360], (7, 30), seed=5)

    assert full.origins[: len(cut.origins)] == cut.origins
    steps = {
        dates.index(b) - dates.index(a)
        for a, b in zip(full.origins, full.origins[1:], strict=False)
    }
    assert steps == {walkforward.STEP}
    for model in scoring.MODELS:
        for h in (7, 30):
            for a, b in zip(full.scores[model][h], cut.scores[model][h], strict=False):
                # Same origin, same forecast: later closes changed nothing but what is known.
                assert (a.origin, a.p5, a.p50, a.p95, a.crps) == (
                    b.origin,
                    b.p5,
                    b.p50,
                    b.p95,
                    b.crps,
                )


def test_walk_forward_scores_each_horizon_against_the_close_that_followed() -> None:
    n = 420
    dates, c = weekdays(date(2023, 1, 2), n), closes(n)
    w = walkforward.walk_forward(dates, c, (7, 30), seed=5)

    first = w.scores["gbm"][7][0]
    i = dates.index(first.origin)
    assert first.realised_on == dates[i + 7]
    assert first.realised == pytest.approx((c[i + 7] / c[i] - 1) * 100)
    assert i - walkforward.window_start(dates, i) + 1 > MIN_RETURNS
    # A horizon is scored only where its outcome is known.
    assert all(x.realised_on <= dates[-1] for x in w.scores["gbm"][30])
    assert len(w.scores["gbm"][30]) <= len(w.scores["gbm"][7])


def test_validation_outcomes_are_known_before_the_test_period() -> None:
    n = 480
    dates, c = weekdays(date(2023, 1, 2), n), closes(n)
    w = walkforward.walk_forward(dates, c, (7, 30), seed=5)
    v, t = walkforward.periods(w.scores["gbm"][30], w.split)

    assert v and t
    assert all(x.realised_on <= w.split for x in v)
    assert all(x.origin >= w.split for x in t)

    result = walkforward.evaluate(w)
    assert set(result) == {7, 30}
    assert set(result[30].models) == set(scoring.MODELS)
    assert result[30].models["random_walk"].test.directional_accuracy is None  # type: ignore[union-attr]


def test_walk_forward_needs_two_origins() -> None:
    dates = weekdays(date(2023, 1, 2), 260)
    with pytest.raises(walkforward.TooShort):
        walkforward.walk_forward(dates, closes(260), (7,), seed=1)


# Strategies


FREE = bt.Costs(fee=0.0, slippage=0.0)


def test_buy_and_hold_with_and_without_costs() -> None:
    dates = weekdays(date(2024, 1, 1), 3)
    c = np.array([100.0, 150.0, 200.0])
    hold = bt.plan("staged", c, dates, 12, 0, 0.1)["buy_and_hold"]

    free = bt.replay(c, dates, hold, FREE)
    assert free.final_value == pytest.approx(20_000)
    assert free.total_return == pytest.approx(1.0)
    assert (free.contributed, free.trades) == (10_000, 1)

    paid = bt.replay(c, dates, hold, bt.Costs(fee=3.0, slippage=0.001))
    shares = (10_000 - 3) / (100 * 1.001)
    assert paid.final_value == pytest.approx(shares * 200)
    assert paid.costs == pytest.approx(3 + shares * 0.1)
    assert paid.invested == pytest.approx(10_000)


def test_staged_dca_buys_over_the_chosen_months() -> None:
    dates = weekdays(date(2024, 1, 3), 400)
    c = np.full(400, 100.0)
    dca = bt.plan("staged", c, dates, 6, 0, 0.1)["dca"]

    assert [dates[i] for i, _ in dca.orders][:2] == [date(2024, 1, 3), date(2024, 2, 1)]
    assert len(dca.orders) == 6
    assert sum(a for _, a in dca.orders) == pytest.approx(bt.CAPITAL)

    # A period shorter than the plan leaves the rest of the cash idle.
    short = bt.plan("staged", c[:45], dates[:45], 12, 0, 0.1)["dca"]
    assert bt.replay(c[:45], dates[:45], short, FREE).invested == pytest.approx(3 * bt.CAPITAL / 12)


def test_full_period_dca_spreads_the_capital_over_every_month() -> None:
    dates = weekdays(date(2024, 1, 1), 261)  # one year
    dca = bt.plan("full", np.full(261, 100.0), dates, 12, 0, 0.1)["dca"]

    assert len(dca.orders) == 12
    assert all(a == pytest.approx(bt.CAPITAL / 12) for _, a in dca.orders)


def test_monthly_contributions_give_every_strategy_the_same_money() -> None:
    dates = weekdays(date(2024, 1, 1), 261)
    c = np.linspace(100, 150, 261)
    c[100] = 80.0  # one dip
    p = bt.plan("monthly", c, dates, 12, 500, 0.1)
    results = {k: bt.replay(c, dates, v, FREE) for k, v in p.items()}

    assert {r.contributed for r in results.values()} == {6_000}
    assert p["buy_and_hold"].deposits == [(0, 6_000)]  # the same total, all on the first day
    assert results["dca"].trades == 12
    # Dip buying saves the deposits and spends all of them on the dip.
    assert results["dip_buying"].trades == 1
    assert results["dip_buying"].invested == pytest.approx(500 * 5)  # Jan to May have arrived


def test_annual_return_is_money_weighted() -> None:
    dates = [date(2024, 1, 1), date(2024, 7, 1), date(2025, 1, 1)]
    deposits = np.array([100.0, 100.0, 0.0])
    # 100 for a year and 100 for half a year, both at 10% a year.
    final = 100 * 1.1 ** (366 / 365.25) + 100 * 1.1 ** (184 / 365.25)
    assert bt.irr(deposits, dates, final) == pytest.approx(0.10, abs=1e-6)
    # A single deposit on the first day: the IRR is the CAGR.
    one = np.array([100.0, 0.0, 0.0])
    assert bt.irr(one, dates, 121) == pytest.approx(1.21 ** (365.25 / 366) - 1, abs=1e-6)


def test_deposits_do_not_count_as_returns() -> None:
    dates = weekdays(date(2024, 1, 1), 4)
    values = np.array([100.0, 210.0, 210.0, 189.0])  # +5% with a deposit of 105, 0%, -10%
    deposits = np.array([100.0, 105.0, 0.0, 0.0])
    m = bt.measure(values, deposits, dates, 0, 0, 0)

    assert m.max_drawdown == pytest.approx(0.1)
    assert m.cvar == pytest.approx(0.1)  # worst day of three
    assert m.contributed == 205
    assert m.total_return == pytest.approx(189 / 205 - 1)


def test_dip_days_reset_the_high_after_each_buy() -> None:
    c = np.array([100.0, 110.0, 99.0, 98.0, 90.0, 85.0, 95.0, 80.0])
    # 99 is 10% below 110; the high resets to 99, so 85 is next; then 80 is 10% below 95.
    assert bt.dips(c, 0.10, None) == [2, 5, 7]
    assert bt.dips(c, 0.10, 2) == [2, 5]


def test_risk_measures() -> None:
    dates = weekdays(date(2024, 1, 1), 5)
    values = np.array([100.0, 110.0, 99.0, 104.5, 110.0])
    m = bt.measure(values, np.array([100.0, 0, 0, 0, 0]), dates, 0, 0, 0)

    assert m.max_drawdown == pytest.approx(0.1)
    assert m.sharpe is not None and m.sortino is not None and m.sortino > m.sharpe > 0

    flat = bt.measure(np.full(5, 100.0), np.array([100.0, 0, 0, 0, 0]), dates, 0, 0, 0)
    assert (flat.sharpe, flat.sortino, flat.max_drawdown, flat.total_return) == (None, None, 0, 0)

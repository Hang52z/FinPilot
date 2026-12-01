"""Return statistics, GARCH fitting and Monte Carlo simulation, on synthetic data."""

import numpy as np
import pytest

from app.forecast.garch import FitError, fit
from app.forecast.returns import drawdowns, log_returns, rolling_volatility, statistics
from app.forecast.simulation import Spec, simulate, summarize, target_probabilities

# Statistics ----------------------------------------------------------------------------------


def test_log_returns_and_drawdowns() -> None:
    closes = np.array([100.0, 110.0, 99.0, 121.0])

    assert np.allclose(np.exp(log_returns(closes)), [1.1, 0.9, 121 / 99])
    assert np.allclose(drawdowns(closes), [0, 0, 0.1, 0])
    with pytest.raises(ValueError):
        log_returns(np.array([100.0, 0.0]))


def test_rolling_volatility_is_annualised() -> None:
    r = np.array([0.01, -0.01] * 20)
    vol = rolling_volatility(r, 21)

    assert vol.size == 20
    assert vol[-1] == pytest.approx(r[-21:].std(ddof=1) * np.sqrt(252))
    assert rolling_volatility(r, 100).size == 0


def test_statistics_flag_outliers_and_report_drawdowns() -> None:
    rng = np.random.default_rng(1)
    r = rng.normal(0, 0.01, 999)
    r[500] = -0.2  # a crash
    closes = 100 * np.exp(np.concatenate([[0], np.cumsum(r)]))

    s = statistics(closes, gaps=2)

    assert s.observations == 999
    assert s.outliers == 1
    assert s.gaps == 2
    assert s.max_drawdown >= 1 - np.exp(-0.2)
    assert 0 <= s.current_drawdown <= s.max_drawdown
    assert s.skewness < 0  # the crash makes the distribution lean left
    assert s.excess_kurtosis > 3  # and gives it a fat tail
    assert s.annual_volatility == pytest.approx(s.volatility * np.sqrt(252))
    assert set(s.rolling_volatility) == {21, 63}


# GARCH ---------------------------------------------------------------------------------------


def garch_returns(n: int, seed: int = 7) -> np.ndarray:
    """Returns from a known GARCH(1,1)-t: omega 2e-6, alpha 0.08, beta 0.9, nu 6, mu 5e-4."""
    rng = np.random.default_rng(seed)
    omega, alpha, beta, nu, mu = 2e-6, 0.08, 0.9, 6.0, 5e-4
    var, out = omega / (1 - alpha - beta), np.empty(n)
    for t in range(n):
        shock = np.sqrt(var) * rng.standard_t(nu) * np.sqrt((nu - 2) / nu)
        out[t] = mu + shock
        var = omega + alpha * shock**2 + beta * var
    return out


def test_garch_recovers_known_parameters() -> None:
    g = fit(garch_returns(4000))

    assert g.alpha == pytest.approx(0.08, abs=0.03)
    assert g.beta == pytest.approx(0.9, abs=0.04)
    assert g.nu == pytest.approx(6, abs=2.5)
    assert g.persistence < 1
    assert g.long_run_variance == pytest.approx(1e-4, rel=0.5)
    assert g.half_life > 0


def test_garch_rejects_unusable_data() -> None:
    with pytest.raises(FitError):
        fit(np.full(500, 0.001))  # no variation
    with pytest.raises(FitError):
        fit(garch_returns(100))  # too short


# Simulation ----------------------------------------------------------------------------------


GBM = Spec("gbm", mu=0.0005, sigma=0.02)


def test_same_seed_same_paths() -> None:
    a = simulate(GBM, 30, 2000, seed=42)
    b = simulate(GBM, 30, 2000, seed=42)
    c = simulate(GBM, 30, 2000, seed=43)

    assert np.array_equal(a.terminal, b.terminal)
    assert np.array_equal(a.bands, b.bands)
    assert not np.array_equal(a.terminal, c.terminal)


def test_gbm_matches_its_distribution() -> None:
    p = simulate(GBM, 90, 100_000, seed=1)

    assert np.median(p.terminal) == pytest.approx(0.0005 * 90, abs=0.005)
    assert p.terminal.std() == pytest.approx(0.02 * np.sqrt(90), rel=0.02)


def test_random_walk_without_volatility_stays_put() -> None:
    p = simulate(Spec("random_walk", 0.0, 0.0), 10, 100, seed=1)
    s = summarize(p, 50.0)

    assert s.terminal == dict.fromkeys((5, 25, 50, 75, 95), 50.0)
    assert (s.probability_of_loss, s.var, s.max_drawdown[95]) == (0, 0, 0)


def test_bootstrap_draws_only_historical_returns() -> None:
    history = np.array([0.01, -0.01])
    p = simulate(Spec("bootstrap", 0.0, 0.01, history=history), 2, 1000, seed=3)

    assert set(np.round(p.terminal, 10)) <= {-0.02, 0.0, 0.02}


def test_garch_paths_have_fat_tails() -> None:
    g = fit(garch_returns(3000))
    p = simulate(Spec("garch", g.mu, 0.01, garch=g), 30, 50_000, seed=5)
    daily = simulate(Spec("garch", g.mu, 0.01, garch=g), 1, 50_000, seed=5).terminal
    z = (daily - daily.mean()) / daily.std()

    assert np.mean(z**4) - 3 > 1  # Student-t innovations: excess kurtosis
    assert np.all(np.diff(p.bands[-1]) > 0)


def test_summary_measures() -> None:
    p = simulate(GBM, 30, 20_000, seed=9)
    s = summarize(p, 100.0)

    assert list(s.terminal.values()) == sorted(s.terminal.values())
    assert len(s.bands) == 30
    assert s.cvar >= s.var > 0
    assert 0 < s.downside_probability < s.probability_of_loss < 1
    assert s.max_drawdown[95] >= s.max_drawdown[50] > 0
    assert s.volatility == pytest.approx(0.02 * np.sqrt(252), rel=0.05)
    # VaR is the loss at the 5th percentile price.
    assert s.var == pytest.approx(1 - s.terminal[5] / 100, abs=1e-9)


def test_touching_a_target_is_at_least_as_likely_as_ending_beyond_it() -> None:
    p = simulate(GBM, 30, 20_000, seed=11)

    for target in (80.0, 95.0, 105.0, 120.0):
        end, touch = target_probabilities(p, 100.0, target)
        assert 0 < end <= touch < 1
    up_end, _ = target_probabilities(p, 100.0, 120.0)
    far_end, _ = target_probabilities(p, 100.0, 150.0)
    assert far_end < up_end

"""Fitting a model to daily log returns, and rebuilding it from stored parameters. Pure, no I/O."""

import logging
from datetime import timedelta

import numpy as np

from app.forecast import returns as stats
from app.forecast.garch import FitError, Garch, fit
from app.forecast.simulation import ModelName, Spec

log = logging.getLogger(__name__)

WINDOW = timedelta(days=1827)  # five years of closes
MIN_RETURNS = 250  # about one year; GARCH needs at least this many


def model_spec(model: ModelName, parameters: dict[str, float], history: stats.Floats) -> Spec:
    """The simulation model from stored parameters."""
    mu, sigma = parameters["mu"], parameters["sigma"]
    if model == "garch":
        g = Garch(
            mu=mu,
            omega=parameters["omega"],
            alpha=parameters["alpha"],
            beta=parameters["beta"],
            nu=parameters["nu"],
            last_variance=parameters["last_variance"],
            log_likelihood=parameters["log_likelihood"],
            observations=int(parameters["observations"]),
        )
        return Spec("garch", mu, sigma, garch=g)
    if model == "bootstrap":
        return Spec("bootstrap", mu, sigma, history=history)
    return Spec(model, mu, sigma)


def fit_model(model: ModelName, r: stats.Floats) -> tuple[ModelName, str | None, dict[str, float]]:
    """Fitted parameters. GARCH falls back to GBM, and says so, when it cannot be fitted."""
    sigma = float(r.std(ddof=1))
    base = {"mu": 0.0 if model == "random_walk" else float(r.mean()), "sigma": sigma}
    if model != "garch":
        return model, None, base
    try:
        g = fit(r)
    except FitError as e:
        log.info("GARCH fit failed (%s); using GBM", e)
        return "gbm", "garch_fit_failed", base
    return (
        "garch",
        None,
        {
            "mu": g.mu,
            "sigma": sigma,
            "omega": g.omega,
            "alpha": g.alpha,
            "beta": g.beta,
            "nu": g.nu,
            "persistence": g.persistence,
            "half_life": g.half_life,
            "long_run_volatility": float(np.sqrt(g.long_run_variance * stats.TRADING_DAYS)),
            "last_variance": g.last_variance,
            "log_likelihood": g.log_likelihood,
            "observations": float(g.observations),
        },
    )

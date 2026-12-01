"""GARCH(1,1) with Student-t innovations, fitted by maximum likelihood.

    r_t = mu + e_t,  e_t = sigma_t * z_t,  z_t ~ standardised Student-t(nu)
    sigma_t^2 = omega + alpha * e_{t-1}^2 + beta * sigma_{t-1}^2

Returns are scaled to percent for the optimiser and parameters are reported per unit (fractions).
A fit is rejected, never adjusted, when the optimiser fails or the model is not stationary.
"""

from dataclasses import dataclass

import numpy as np
from scipy.optimize import minimize
from scipy.special import gammaln

from app.forecast.returns import Floats

SCALE = 100.0  # percent returns keep the parameters near 1 for the optimiser
MAX_PERSISTENCE = 0.999  # alpha + beta at or above this is treated as non-stationary
NU_BOUNDS = (2.1, 100.0)
MIN_STD = 1e-8  # below this the returns are flat and the likelihood is undefined


class FitError(Exception):
    """The model could not be fitted to these returns."""


@dataclass(frozen=True)
class Garch:
    mu: float  # daily mean log return
    omega: float
    alpha: float
    beta: float
    nu: float  # degrees of freedom of the Student-t innovations
    last_variance: float  # conditional variance for the first forecast day
    log_likelihood: float
    observations: int

    @property
    def persistence(self) -> float:
        return self.alpha + self.beta

    @property
    def half_life(self) -> float:
        """Days for a volatility shock to halve; 0 when shocks do not persist."""
        if self.persistence <= 0:
            return 0.0
        return float(np.log(0.5) / np.log(self.persistence))

    @property
    def long_run_variance(self) -> float:
        return self.omega / (1 - self.persistence)


def _variances(e: Floats, omega: float, alpha: float, beta: float, start: float) -> Floats:
    """Conditional variances sigma_t^2 for t = 0..n (the last one is the next day's)."""
    out = np.empty(e.size + 1)
    out[0] = start
    for t in range(e.size):
        out[t + 1] = omega + alpha * e[t] ** 2 + beta * out[t]
    return out


def _t_log_density(e: Floats, variance: Floats, nu: float) -> Floats:
    """Log density of e under a Student-t scaled to the given variance."""
    const = gammaln((nu + 1) / 2) - gammaln(nu / 2) - 0.5 * np.log(np.pi * (nu - 2))
    out: Floats = (
        const - 0.5 * np.log(variance) - (nu + 1) / 2 * np.log1p(e**2 / (variance * (nu - 2)))
    )
    return out


def fit(returns: Floats) -> Garch:
    """Maximum-likelihood fit to daily log returns. Raises FitError when the fit is unusable."""
    if returns.size < 250:
        raise FitError("at least 250 returns are needed")
    if not returns.std() > MIN_STD:
        raise FitError("returns do not vary")
    r = returns * SCALE
    start = float(r.var())

    def negative_log_likelihood(p: Floats) -> float:
        mu, omega, alpha, beta, nu = (float(x) for x in p)
        if alpha + beta >= MAX_PERSISTENCE:
            return 1e10
        e = r - mu
        var = _variances(e, omega, alpha, beta, start)[:-1]
        return float(-_t_log_density(e, var, nu).sum())

    x0 = np.array([r.mean(), start * 0.05, 0.08, 0.9, 8.0])
    bounds = [(None, None), (1e-8, None), (0.0, 1.0), (0.0, 1.0), NU_BOUNDS]
    result = minimize(negative_log_likelihood, x0, method="L-BFGS-B", bounds=bounds)
    mu, omega, alpha, beta, nu = (float(x) for x in result.x)
    if not result.success or not np.isfinite(result.fun):
        raise FitError(f"optimiser did not converge: {result.message}")
    if alpha + beta >= MAX_PERSISTENCE:
        raise FitError("not stationary")
    e = r - mu
    last = float(_variances(e, omega, alpha, beta, start)[-1])
    return Garch(
        mu=mu / SCALE,
        omega=omega / SCALE**2,
        alpha=alpha,
        beta=beta,
        nu=nu,
        last_variance=last / SCALE**2,
        log_likelihood=float(-result.fun + r.size * np.log(SCALE)),
        observations=int(r.size),
    )

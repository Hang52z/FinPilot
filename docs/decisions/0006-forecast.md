# 0006 — Quantitative forecast engine

Date: 2026-12-02 · Status: Accepted; `validated` and model history are settled by [0007](0007-backtesting.md)

## Distributions, not price targets

Every model produces 10,000 (up to 100,000) simulated price paths. The app shows their quantiles, a
fan chart and risk measures; no single "predicted price" exists in the API. Until Phase 5 backtests
the models, every forecast carries `validated: false` and the app says it is not a trading signal.

## Dependencies: NumPy and SciPy, not `arch`

Simulation needs vectorised arithmetic over 100,000 paths (NumPy). GARCH needs a bounded optimiser and
the log-gamma function (SciPy). The `arch` package would add pandas and statsmodels for one model; a
GARCH(1,1)-t likelihood is 40 lines that a unit test checks by recovering known parameters from
simulated data. pandas is not needed: closes are one array.

## Models

- Baselines (PLAN 4.2): random walk (zero drift), GBM (historical mean and volatility) and historical
  bootstrap. They are the benchmarks Phase 5 compares against.
- GARCH(1,1) with Student-t innovations (PLAN 4.3): volatility clusters and tails are fat, which the
  baselines miss. Fitted by maximum likelihood on percent returns (well-scaled for L-BFGS-B), bounded
  parameters, rejected when the optimiser fails or α + β ≥ 0.999. Rejected fits fall back to GBM and
  the response names both models and the reason. Nothing is substituted silently.
- Advanced models (PLAN 4.5: jumps, EGARCH, regimes, ensembles) wait until Phase 5 shows the
  baselines and GARCH are measurably useful.

Drift is the historical mean (except the random walk). For a stock that rose steeply over the window
this extrapolates that rise; the random walk shows the zero-drift alternative side by side.

## Stored, reproducible, never overwritten

PLAN requires saving the seed and parameters, generation time and data cut-off, and never overwriting
forecasts. One insert-only table, `forecasts`, holds each run: inputs (model, horizon, paths, seed,
data window), fitted parameters and return statistics (JSONB), and the result (quantiles, bands,
risk measures as JSONB). JSONB keeps one row per run instead of the three tables sketched in PLAN §6;
Phase 5 can add columns or tables when it needs to query individual quantiles.

- A run is unique per security, model, horizon, path count and `data_as_of`. Repeating a request
  returns the stored run, so a forecast does not change between views on the same data.
- Target probabilities depend on a user's price, so they are not stored: the stored simulation is
  re-run from its seed and parameters (deterministic) and measured. 100,000 × 180 days takes about
  one second.
- Seeds are 53-bit so JavaScript clients can show and copy them exactly.
- Reproduction also depends on the NumPy version, which each run records.

## Model history deferred to Phase 5

PLAN lists "model history performance" among Phase 4 screens. Forecasts stored from today mature only
after their horizon (up to 180 trading days), so the section would be empty for months. Phase 5 builds
it properly from rolling-origin backtests over past data.

## Effects

- UX: a Forecast section: horizon tabs, a fan chart (5–95% and 25–75% bands, median), model tabs, ten
  risk figures, a target price with end and touch probabilities, model parameters and return
  statistics on request, and a caption with model, paths, seed, data window and generation time.
- DX: pure, unit-tested statistics, GARCH and simulation modules; API tests on synthetic prices.
- AX: every run is a row with its inputs; the API documents each measure's definition.

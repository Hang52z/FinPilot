# 0007 — Backtesting and model evaluation

Date: 2026-12-02 · Status: Accepted

## Two questions, two modules

- **Are the forecasts any good?** A walk-forward backtest scores every forecast model against what
  happened. It lives in `forecast/` (`scoring.py`, `walkforward.py`, `backtest.py`) because it fits
  and simulates the same models with the same code, and because the forecast's `validated` flag
  depends on it. A separate `evaluation/` module would import `forecast` and be imported by it.
- **What would simple investing have done?** `strategies/` replays the benchmark strategies (buy and
  hold, dollar-cost averaging, dip buying) on adjusted closes after fees and slippage.

Forecasts are not turned into trading rules. Nothing shows they are useful for trading, and a rule
with tuned thresholds would invite overfitting. The strategies are benchmarks a model-driven strategy
would have to beat, if one is ever proposed.

## Walk-forward backtest

- Every 21 trading days over the last ten years, each model is fitted to the five years of closes up
  to that day (the live forecast's window), simulated with 2,000 paths, and scored at 7, 30, 90 and
  180 trading days against the close that followed. Nothing after an origin is used: fitting,
  simulation and the bootstrap sample all read only closes up to it (no look-ahead).
- Adjusted closes are rescaled when a later split or dividend happens. Ratios, and so returns, are
  unchanged by a split; a dividend adjustment changes earlier returns only by its yield. Scores are on
  returns, never on price levels, so no future price level leaks in.
- All models share each origin's seed (common random numbers): differences are between models.
- Origins are split in time. The first half is validation, the second test. Validation forecasts
  whose outcome falls after the first test origin are dropped, so the test period never informs a
  choice (no leakage across the split).
- **Selection** (validation): models are ordered simplest first (random walk, GBM, bootstrap, GARCH).
  A more complex model replaces a simpler one only when its CRPS is lower by more than two standard
  errors of the paired difference. Overlapping horizons share outcomes, so the standard error uses
  `count × min(1, 21 / horizon)` independent outcomes. If an advanced model cannot be shown to be
  better, the simpler one stays (PLAN Phase 5).
- **Validated** (test): enough independent outcomes (≥ 10), the 5–95% range holding the outcome 90%
  of the time within two binomial standard errors, and a CRPS no worse than the random walk. A
  forecast's `validated` is this verdict for its model and horizon from the latest complete backtest.
  With ten years of origins, 90- and 180-day horizons have about 13 and 6 independent outcomes in the
  test half; 180 days cannot be validated, which is the honest answer.
- Metrics follow PLAN: MAE and RMSE of the median, Brier score of the probability of loss, CRPS,
  50% and 90% interval coverage, directional accuracy (none for the random walk, which has no drift).
  Validation and test results are both reported for every model, including the poor ones.

### Running and storing

A backtest takes tens of seconds (one GARCH fit per origin), too long for a request. `POST` stores a
`running` row and runs it after the response (FastAPI background task, same process); the app polls.
A run still `running` after 30 minutes was interrupted (e.g. a restart) and is marked `failed`. Each
run (`backtests`) keeps its seed, method version, settings, NumPy and SciPy versions, metrics and
every individual score, and is never changed after it finishes; failed runs keep the reason. One run
per security and close: asking again on the same data returns it. A job queue waits for Phase 8,
when scheduled jobs need one.

### Live forecasts

PLAN asks to compare real outcomes with past forecasts daily. Stored forecasts (`forecasts`) are
scored once their horizon has passed (`forecast_evaluations`, insert-only), by re-running the stored
simulation from its seed. Scoring happens when the backtest results are read; the Phase 8 scheduler
will call the same code after each price sync.

## Strategies

- Three ways the money arrives, as the user asked: **staged** (10,000 at the start, DCA over 6, 12
  or 24 months), **whole period** (10,000 at the start, DCA every month of the period) and **monthly**
  (a fixed amount, e.g. 500, at the start of each month). Every strategy in a comparison receives
  the same total. In monthly mode DCA buys on arrival, dip buying saves the money for falls, and buy
  and hold is the reference that has the same total on the first day (the user chose this over
  giving the other strategies a different amount).
- Deposits are not returns. The annual return is money-weighted (IRR), which equals CAGR when all
  money arrives on the first day; drawdown, Sharpe, Sortino and CVaR use daily time-weighted
  returns. Total return is on the money deposited.
- Dip buying buys after the close falls the chosen percentage below the highest close since the last
  buy: 20% of the capital each time, or all saved cash in monthly mode.
- Costs: a fixed fee per trade (default 3) and slippage (default 0.05%, paid on the buy price). Costs,
  dip and monthly amount are editable and returned with the result. Fractional shares; idle cash
  earns nothing; holdings are valued at the close without selling costs. Sharpe and Sortino use a
  zero risk-free rate (no rate data source yet).
- Stateless and computed on request (milliseconds), like valuation: the same closes and assumptions
  give the same result, and the response states the period, assumptions and data cut-off.

## Biases

- Look-ahead and leakage: see the walk-forward rules above.
- Survivorship: backtests use one company the user chose, which is still listed today. That overstates
  what investing at the time would have done. There is no index-membership history to remove the
  bias, so the app states it next to the results.

## Deferred

- AUD/USD: no exchange-rate source yet (decided with the user); results are in the security's
  currency. Phase 6 adds the base currency and the rate source together.
- Model-driven strategies: see above.

## Effects

- UX: a Backtest block in the Forecast section (each model's test results at the chosen horizon, the
  selected and validated models, live record, run or update) and a Strategies section (three
  strategies over 1, 3, 5 or 10 years in three funding modes with editable costs). The forecast says when its model passed.
- DX: scoring, walk-forward and strategies are pure and unit-tested; API tests use synthetic prices.
- AX: every run, score and setting is stored or returned; `docs/api.md` defines each metric and rule.

# Changelog

## Unreleased

### Phase 10 — Deployment & Personal Release (in progress)

- Android APK builds on EAS: `apps/mobile/eas.json` (`preview` profile, internal distribution) and
  `make apk`. The API address comes from the EAS `preview` environment, not the repository.
- `npm run check` builds the web app into `.expo/web-check` instead of `dist`, so a check no longer
  replaces a deployed build.

### Phase 9 — Authentication, Privacy & Security

- Accounts in the database (`users`): sign-up (`POST /api/v1/auth/register`, closed until
  `REGISTRATION_OPEN=true`), sign-in, sign-out, password change (signs other devices out), and
  `make user` to add an account or reset a password on the server.
- Sessions: 15-minute access tokens checked against their session on every request, and refresh
  tokens that rotate on each use; reusing a replaced refresh token ends the session. The phone app
  keeps its refresh token in the device keychain (expo-secure-store), the web app in an HttpOnly,
  Secure, SameSite=Strict cookie; access tokens stay in memory.
- Every personal table has an owner: watchlist, portfolio, conversations, alerts, notifications,
  notification settings, push devices and reports are per user; the daily job runs for each user.
  Market data, filings and forecasts stay shared. Isolation is tested for every resource.
- Limits: 300 requests a minute per user (`rate_limited`), 5 wrong passwords per username in 15
  minutes, 10 sign-ups an hour; the AI token budget is per user.
- Audit log (`audit_events`) of sign-ins, failures, sign-outs, password changes, refresh token reuse,
  exports and deletions, without names, passwords or tokens.
- Account page in the app: change password, export all data as JSON (`GET /api/v1/account/export`),
  delete the account with all its data (`DELETE /api/v1/account`).
- `make backup` and `make restore-check` (restores into a scratch database and compares every
  table); production refuses to start with an `AUTH_SECRET` shorter than 32 characters.
- Migration `0009` adds `users`, `auth_sessions`, `audit_events` and `user_id` columns, and gives
  existing data to the account in `AUTH_USERNAME`/`AUTH_PASSWORD_HASH` (same password).
- Breaking: `make password` is replaced by `make secret` and `make user`; sign-in returns
  `access_token`/`refresh_token` instead of `token`, so every device signs in once again.

### Phase 8 — Automated Reports & Notifications

- A background worker (`worker` service) runs the daily job after each NYSE session's close data is
  ready (holidays and weekends skipped): price sync, 30-day forecasts, scoring of matured forecasts,
  SEC filings, alerts, and a daily report with an optional model-written summary. Stale prices never
  make a report or fire an alert; a failed report is retried and never delivered.
- Alerts: price crossing above or below, daily move, volatility, drawdown, probability of a 10% fall,
  portfolio concentration, and new earnings filings; cooldown and once-per-day delivery.
- An inbox (`/api/v1/notifications`) with notification settings: daily report time and time zone
  (default 10:30 Australia/Melbourne), language, and an on/off switch per category. Every
  notification is created once and opens its stock, report or portfolio page.
- Push delivery through Expo, ready for the phone app (`/api/v1/notifications/devices`).
- App: the daily report on Home and on its own page; a bell in the header opens the inbox; alerts
  are added, switched off and deleted in one place; notification settings in Settings.
- Migration `0008` adds `reports`, `alerts`, `notifications`, `notification_settings` and
  `push_devices`.

### Phase 7 — AI Financial Research Agent

- A research assistant in the AI tab: free chat that answers with nine read-only tools over the
  app's data and models (quote, price history, financials, filings, valuation with optional
  assumptions, price forecast with target probabilities, model performance, portfolio and risk,
  position scenario). It cannot change data or place trades.
- Any OpenAI-compatible model server (`LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`); tested with a
  local Ollama `gemma4:12b`.
- Answers stream as server-sent events (`POST /api/v1/agent/chat`) with each tool call, its data card
  and sources. Stop keeps what was written; retry replaces the last answer; a resent question is
  stored once (`request_id`).
- Evidence check: numbers in an answer that no tool returned are listed under it.
- Conversations are stored (`/api/v1/agent/conversations`); each answer records tokens and cost;
  `GET /api/v1/agent/usage` and Settings show the month's use; `LLM_MONTHLY_TOKEN_BUDGET` caps it.
- `make eval` runs twelve key questions against the configured model and real data.
- Migration `0007` adds `conversations` and `chat_messages`.

### Phase 6 — Portfolio Management

- One personal portfolio with a base currency (AUD by default, changeable before the first
  transaction). Buys and sells with quantity, price, fee and the exchange rate of the day; deposits
  and withdrawals in the base currency. Recording is idempotent (`request_id`); every edit or deletion
  is checked by replaying all transactions, so a sale can never exceed the shares held.
- Holdings, average cost (fees included), realised and unrealised gains in the trade and base
  currencies (exchange-rate gains included), cash, total value and allocation, all replayed from the
  transactions. Splits adjust earlier purchases.
- Current exchange rates entered by hand with their date; values that need a missing rate stay null.
- Risk of today's holdings over the past year: volatility, max drawdown, one-day VaR and CVaR,
  largest holding and effective number of holdings.
- Position scenario: buying at target prices within a cash reserve and maximum exposure, compared with
  holding and with buying everything now, at today's price, each target and half the lowest price.
  Stateless; never changes the recorded portfolio.
- `GET`/`PATCH /api/v1/portfolio`, `PUT /api/v1/portfolio/fx/{currency}`,
  `/api/v1/portfolio/transactions` (list, create, replace, delete), `POST /api/v1/portfolio/scenario`.
  Migration `0006` adds `portfolios`, `transactions` and `fx_rates`.
- App: the Portfolio tab (value, holdings, exchange rates, risk, transactions), a transaction form,
  and a Position plan section on the stock page.

### Sign-in

- One account set on the server (`AUTH_USERNAME`, `AUTH_PASSWORD_HASH`, `AUTH_SECRET`; `make password`
  prints them). Every API route except `/health` and `/auth/login` now needs a token.
- `POST /api/v1/auth/login` (scrypt password check, 30-day signed token, lockout after 5 wrong
  passwords in 15 minutes) and `GET /api/v1/auth/me`.
- App: sign-in screen before everything else; the session survives restarts; Settings shows the
  account and Sign out; an expired token signs out.

### Phase 5 — Backtesting & Model Evaluation

- Walk-forward backtest of every forecast model: an origin every 21 trading days over ten years, each
  fitted only to data up to it, scored at 7, 30, 90 and 180 days with MAE, RMSE, Brier score, CRPS,
  50% and 90% interval coverage and directional accuracy.
- Validation and test periods split in time, without outcomes crossing the split. A model is selected
  on validation (a more complex model must beat a simpler one beyond chance) and validated on test
  (calibrated 90% range, CRPS no worse than the random walk). The forecast's `validated` now comes
  from the latest backtest.
- Runs stored with seed, method version, settings and library versions, including failed runs
  (`backtests`); stored forecasts scored against actual closes once their horizon has passed
  (`forecast_evaluations`). `GET`/`POST /api/v1/forecast/{symbol}/backtest`.
- Benchmark strategies: buy and hold, dollar-cost averaging and dip buying, with a fee per trade and
  slippage, over 1, 3, 5 or 10 years. Three funding modes: a capital bought over 6, 12 or 24 months,
  a capital spread over the whole period, or a fixed monthly amount. Total return, money-weighted
  annual return (IRR), and time-weighted max drawdown, Sharpe, Sortino and daily CVaR.
  `GET /api/v1/strategies/{symbol}`.
- Stock page: a Backtest block in the Forecast section and a Strategies section with editable costs
  and the survivorship-bias notice.
- Not included: AUD/USD conversion (no exchange-rate source yet; Phase 6).

### Phase 4 — Quantitative Forecast Engine

- Return statistics from five years of adjusted closes: log returns, historical and rolling (21/63-day)
  volatility, drawdowns, skewness, excess kurtosis, outlier days and data gaps.
- Models: random walk, GBM, historical bootstrap and GARCH(1,1) with Student-t innovations (maximum
  likelihood; falls back to GBM, visibly, when it cannot be fitted).
- Monte Carlo: 10,000 paths by default, up to 100,000; horizons of 7, 30, 90 and 180 trading days.
- Outputs: P5–P95 price quantiles for every day, expected return, volatility, probability of loss,
  probability of a 10% fall, 95% VaR and CVaR, max drawdown distribution, and, for a target price,
  the probability of ending beyond it versus reaching it at any time.
- Runs are stored insert-only (`forecasts`) with seed, parameters, generation time and data cut-off,
  reused on the same data and never overwritten. `GET /api/v1/forecast/{symbol}`.
- New dependencies: NumPy and SciPy.
- Stock page: Forecast section with a fan chart, horizon and model tabs, risk measures, target price
  probabilities and model details; marked as not yet validated and not a trading signal.

### Phase 3 — Valuation Engine

- Three-stage DCF from trailing-twelve-month free cash flow (else the last fiscal year): high growth,
  linear fade to terminal growth, Gordon terminal value; equity = enterprise value + cash − debt.
- Bear / base / bull scenarios (high growth ∓ 5 points) and a discount rate × terminal growth
  sensitivity grid.
- Reverse DCF: the growth the current price implies, next to 3- and 5-year revenue and 3-year FCF CAGR.
- Relative valuation: P/E and P/FCF at each of the last ten fiscal year ends (close and share count
  known then, split-adjusted), their median and range, and the value at the median.
- Peer comparison: user-chosen peers (up to five, remembered on the device) with their trailing
  P/E and P/FCF and the value at the peer median.
- `GET /api/v1/valuation/{symbol}` (assumptions as query parameters, validated; terminal growth must
  be below the discount rate) and `/valuation/{symbol}/peers`. Nothing is stored: results are
  recomputed and reproducible.
- Stock page: Valuation section with scenarios, editable assumptions, sensitivity, reverse DCF,
  multiples and peers; labelled as model estimates, not price targets.

### Phase 2 — Financial Fundamentals

- SEC EDGAR provider: ticker → CIK, 10-K/10-Q/8-K filing index and XBRL company facts, stored in
  Postgres (`companies`, `filings`, `financial_facts`). Needs `SEC_USER_AGENT`.
- Annual and quarterly revenue, gross profit, operating income, net income, diluted EPS and shares,
  operating cash flow, capex, free cash flow, cash, long-term debt; margins and year-over-year growth.
- Every value names its XBRL concept and filing; report period and filing date are separate.
  Restatements are kept, the latest known value is used, and any past date can be reconstructed.
- Missing quarters are derived from year-to-date totals and marked; missing values stay null.
- Market cap, P/E and P/FCF (trailing twelve months) from the stored daily close, split-adjusted.
- `GET /api/v1/fundamentals/{symbol}` and `/filings`; `company_not_found` for symbols without an SEC
  registrant.
- Stock page: Financials section with annual/quarterly key metrics, a revenue / net income / free
  cash flow chart, and the latest reports and earnings releases linking to sec.gov.

### Stock page

- Interactive chart: hover (mouse) or press and drag (touch) to read any day's price and date;
  screen readers step through points.
- Summary under the chart: open, high, low, previous close, 52-week high and low, volume and
  3-month average volume (computed by the API), plus the company description.

### Fixes

- Desktop web layout: left sidebar instead of stretched bottom tabs, content in a centered 720 px
  column, page titles aligned with the content, taller chart. Phone layout unchanged.
- Local web app works on any port: in development the API accepts `localhost` on any port
  (Expo moves to 8082 when 8081 is busy, which made every request fail).
- Home no longer shows "Can't reach server" twice.

### Phase 1 — Market Data

- US stock and ETF search, security info and daily price history from Tiingo, stored in Postgres.
- Incremental, idempotent sync; full refresh after splits and dividends; invalid bars rejected.
- Tiingo plan limits enforced from settings and recorded in `provider_usage`; stored data is served
  when the provider fails or a limit is reached.
- Watchlist API and app: Home lists the watchlist, Research searches, stock detail shows price,
  change, chart with ranges, source and date; star adds or removes from the watchlist.
- One error format for the API (`{"error": "<code>"}`), translated in the app.

### Web

- The app also builds for the web (`make web`, `npm run build:web`); CI checks the web build.
- Cloudflare Pages setup documented; security headers in `apps/mobile/public/_headers`.
- `<html lang>` follows the chosen language.
- Development API allows the local web origin by default.

### Phase 0 — Project Foundation

- FastAPI backend with settings, SQLAlchemy, Alembic baseline migration and `GET /api/v1/health`.
- Docker Compose for development and an isolated test stack; `make` entry points.
- Expo app shell: Home, Research, AI and Portfolio tabs; Settings modal with English / 中文 switch.
- Design tokens with light and dark themes.
- CI: backend and mobile checks, tracked-secret guard.

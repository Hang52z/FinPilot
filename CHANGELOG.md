# Changelog

## Unreleased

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

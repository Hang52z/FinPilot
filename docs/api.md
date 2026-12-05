# API

Base path: `/api/v1`. JSON only. Interactive docs at `/docs` outside production.

## Conventions

- **Errors** are always `{"error": "<code>"}` with a stable machine code; the client translates it.
  Request validation errors are `422 {"error": "invalid_request", "fields": [...]}`.
- **Decimals** (prices, changes, reported amounts) are JSON strings to keep exact precision, e.g. `"149.3000"`.
- **Dates**: `date` fields are exchange market dates (`YYYY-MM-DD`); `*_at` fields are UTC timestamps.
- **Symbols** are case-insensitive in requests and upper-case in responses. Allowed: `A–Z 0–9 . -`, 1–10 characters.
- **Sign-in**: every route except `GET /health` and the public `/auth` routes needs
  `Authorization: Bearer <access_token>` (see Auth). Each user sees and changes only their own
  watchlist, portfolio, conversations, alerts, notifications and reports; another user's id answers
  `404` as if it did not exist. Market data, filings and forecasts are shared.

| Code | Status | Meaning |
|---|---|---|
| `invalid_request` | 422 | A parameter or body field is invalid |
| `unauthorized` | 401 | No token, or the token or its session is invalid, expired or ended |
| `invalid_credentials` | 401 | Wrong username or password |
| `too_many_attempts` | 429 | Too many wrong passwords for this username, or sign-ups; try again later |
| `rate_limited` | 429 | More than the signed-in user's requests per minute |
| `registration_closed` | 403 | Sign-up is closed on this server |
| `username_taken` | 409 | Another account has this username (ignoring case) |
| `invalid_username` | 422 | Not 3–30 of `A–Z a–z 0–9 . _ -` |
| `invalid_password` | 422 | Not 10–200 characters, or the same as the username |
| `auth_not_configured` | 503 | The server has no `AUTH_SECRET`; only `/health` answers |
| `invalid_symbol` | 422 | Symbol has invalid characters or length |
| `symbol_not_found` | 404 | The provider does not know the symbol, or it is not in the watchlist |
| `provider_unavailable` | 503 | The data provider failed and nothing is stored for this request |
| `provider_quota_exceeded` | 503 | A plan limit was reached and nothing is stored for this request |
| `provider_not_configured` | 503 | No provider API key is set and nothing is stored for this request |
| `company_not_found` | 404 | The symbol has no SEC registrant (e.g. most ETFs) |
| `insufficient_history` | 422 | Too few stored closes for a forecast or backtest (about a year is needed), or for the strategy period |
| `transaction_not_found` | 404 | No transaction with this id |
| `insufficient_shares` | 409 | The change would leave a sale of more shares than held at its date; nothing is saved |
| `portfolio_not_empty` | 409 | The base currency can change only before the first transaction |
| `fx_rate_required` | 422 | A trade in another currency than the base currency needs `fx_rate` |
| `invalid_date` | 422 | A date in the future (New York) or before 1970 |
| `same_currency` | 422 | An exchange rate for the base currency itself |
| `llm_not_configured` | 503 | No model server is set (`LLM_BASE_URL`, `LLM_MODEL`) |
| `ai_budget_exceeded` | 429 | The user's `LLM_MONTHLY_TOKEN_BUDGET` for this month is used up |
| `duplicate_request` | 409 | A question with this `request_id` was already received; nothing is stored again |
| `conversation_not_found` | 404 | No conversation with this id |
| `nothing_to_retry` | 409 | The conversation has no messages |
| `alert_not_found` | 404 | No alert with this id |
| `too_many_alerts` | 409 | The user has 100 alerts already |
| `invalid_threshold` | 422 | A threshold outside the alert kind's range |
| `report_not_found` | 404 | No report for that market date (or no complete report yet) |

When the provider fails but data is stored, endpoints return the stored data with `200`; its
`date` / `as_of` / `fetched_at` show how old it is.

## `GET /health`

| Status | Body |
|---|---|
| `200` | `{"status": "ok", "database": "ok", "version": "0.1.0"}` |
| `503` | `{"status": "degraded", "database": "unavailable", "version": "0.1.0"}` |


## Auth

Accounts live in the database. Sign-up is closed until the server sets `REGISTRATION_OPEN=true`;
`make user` adds an account (or a new password) on the server either way.

| Route | Auth | Body → answer |
|---|---|---|
| `GET /auth/registration` | public | `{"open": false}` |
| `POST /auth/register` | public | `{"username", "password", "client"}` → `201` session |
| `POST /auth/login` | public | `{"username", "password", "client"}` → session |
| `POST /auth/refresh` | public | `{"refresh_token"}` (phone) or `{}` with the cookie (web) → session |
| `POST /auth/logout` | token | `204`; ends this session (and clears the web cookie) |
| `POST /auth/password` | token | `{"current_password", "new_password"}` → `204`; other sessions end |
| `GET /auth/me` | token | `{"username": "hang"}` |

A session:

```json
{
  "username": "hang",
  "access_token": "v2.eyJzdWIiOjEsInNpZCI6NywiZXhwIjoxNzk...",
  "expires_at": "2026-12-06T01:15:00Z",
  "refresh_token": "Vb3H...43 characters"
}
```

- `client` is `"app"` (default) or `"web"`. The app receives `refresh_token` and keeps it in the
  device keychain. The web receives `refresh_token: null` and an HttpOnly, Secure, SameSite=Strict
  cookie `finpilot_refresh` scoped to `/api/v1/auth`; send `/auth` requests with credentials.
- Send the access token as `Authorization: Bearer <access_token>`. It lasts 15 minutes
  (`ACCESS_TOKEN_MINUTES`) and is checked against its session on every request, so signing out,
  a password change or account deletion ends it at once. On `401 unauthorized`, refresh once and
  repeat the request; if refresh answers `401`, sign in again.
- Each refresh returns a new refresh token; the old one stops working. A replaced refresh token
  used again within 60 seconds (two requests racing) gets an access token with
  `refresh_token: null` (keep the current one); later, it ends the session, since a copy exists.
- A session unused for 30 days (`SESSION_DAYS`) ends.
- Usernames: 3–30 of `A–Z a–z 0–9 . _ -`, unique ignoring case. Passwords: 10–200 characters, not
  the username.
- Limits: 5 wrong passwords per username within 15 minutes, then `429 too_many_attempts`;
  10 sign-ups an hour in total; 300 requests a minute per signed-in user (`RATE_LIMIT_PER_MINUTE`),
  then `429 rate_limited`. Counters live in the API process; a restart clears them.
- Changing `AUTH_SECRET` signs every device out.

## Account

| Route | Answer |
|---|---|
| `GET /account/export` | JSON file (`Content-Disposition: attachment`) with everything the account owns |
| `DELETE /account` `{"password"}` | `204`; deletes the account and all its data; `401 invalid_credentials` for a wrong password |

The export has `exported_at`, `account` (`username`, `created_at`), `watchlist`, `portfolio`
(`base_currency`, `transactions`, `fx_rates`), `conversations` with their `messages`, `alerts`,
`notification_settings`, `notifications`, `reports` and `push_devices` (platform and date only).
Shared market data, password hashes and push tokens are not included.

## `GET /market/search?q=<text>`

US-listed active stocks and ETFs matching a symbol or company name. Cached for 24 hours per query.

```json
{"results": [{"symbol": "NVDA", "name": "NVIDIA Corp", "asset_type": "stock"}]}
```

`asset_type` is `stock`, `etf`, or `null` when unknown. When the provider is unavailable, matches
from stored securities are returned (`asset_type: null`); with none, the provider error is returned.

## `GET /market/stocks/{symbol}`

```json
{
  "symbol": "NVDA", "name": "NVIDIA Corp", "exchange": "NASDAQ", "description": "...",
  "currency": "USD",
  "last_close": {"date": "2026-11-25", "close": "149.3000", "change": "-6.0800", "change_pct": "-3.91"},
  "source": "tiingo", "fetched_at": "2026-11-25T23:32:49Z"
}
```

`stats` (`null` when no prices are stored) summarises the latest session and recent history:

```json
"stats": {"open": "151.8950", "high": "151.9800", "low": "145.3900", "volume": 185759641,
          "previous_close": "149.3000", "year_high": "243.3700", "year_low": "124.5000",
          "average_volume": 185815036}
```

Prices in `stats` are adjusted to the latest close, so they compare directly with it.
`year_high` / `year_low` cover the 365 days up to the latest close; `average_volume` is the
split-adjusted mean of the last 63 sessions (about three months); `volume` is the latest session's.

`last_close` is the latest **daily close**, not a real-time quote; `null` if no prices are stored.
`change` / `change_pct` compare with the previous close using adjusted prices, so splits do not
distort them; `null` when there is no previous close. `change_pct` is in percent.

## `GET /market/stocks/{symbol}/history?range=1M|3M|6M|1Y|5Y|MAX`

Default `1Y`. Ranges count calendar days back from `as_of` (31, 92, 183, 366, 1827, all).

```json
{
  "symbol": "NVDA", "range": "1Y", "source": "tiingo",
  "as_of": "2026-11-25", "fetched_at": "2026-11-25T23:32:49Z",
  "bars": [{"date": "2025-11-25", "open": "...", "high": "...", "low": "...", "close": "...",
            "adj_close": "...", "volume": 123}]
}
```

Bars are oldest first. `open/high/low/close` are as traded; `adj_close` is split- and
dividend-adjusted and is the value to chart or compute returns from.

## Watchlist

Single-user until accounts arrive (Phase 9).

| Request | Response |
|---|---|
| `GET /watchlist` | `{"items": [{"symbol", "name", "last_close"}], "source", "fetched_at"}`, oldest added first |
| `POST /watchlist` `{"symbol": "NVDA"}` | `201` with the item when added, `200` if already present |
| `DELETE /watchlist/{symbol}` | `204`; `404 symbol_not_found` if not in the watchlist |

## Fundamentals

Financial statements from SEC filings (10-K, 10-Q). US-dollar reporters only; `currency` is `USD`.

### `GET /fundamentals/{symbol}?period=annual|quarterly`

Default `annual`. Periods are oldest first.

```json
{
  "symbol": "NVDA", "cik": 1045810, "name": "NVIDIA CORP", "currency": "USD", "period": "annual",
  "periods": [{
    "fiscal_year": 2026, "fiscal_period": "FY", "start": "2025-01-27", "end": "2026-01-25",
    "filed": "2026-02-25", "form": "10-K", "accession": "0001045810-26-000021",
    "revenue": {"value": "215938000000", "concept": "Revenues",
                "accession": "0001045810-26-000021", "derived": false},
    "gross_profit": {...}, "operating_income": {...}, "net_income": {...}, "eps_diluted": {...},
    "diluted_shares": {...}, "operating_cash_flow": {...}, "capital_expenditure": {...},
    "free_cash_flow": {...}, "cash": {...}, "long_term_debt": {...},
    "gross_margin": "71.07", "operating_margin": "60.38",
    "revenue_growth": "65.47", "earnings_growth": "64.75"
  }],
  "valuation": {
    "price": "180.0000", "price_date": "2026-11-25",
    "shares_outstanding": {"value": "24100000000", "concept": "EntityCommonStockSharesOutstanding", ...},
    "shares_date": "2026-08-21", "market_cap": "4338000000000",
    "ttm_end": "2026-07-26", "ttm_net_income": "192879000000", "ttm_free_cash_flow": "127006000000",
    "pe": "22.49", "price_to_fcf": "34.16"
  },
  "source": "sec", "fetched_at": "2026-11-26T01:00:00Z"
}
```

- **Report period vs filing date**: `start`/`end` are the fiscal period; `filed`, `form` and
  `accession` identify the filing that first reported it. Each value names its XBRL `concept` and the
  `accession` of the filing it comes from (a later amendment if the value was restated).
- **Quarters**: `fiscal_period` is `Q1`–`Q4`. Values not reported for a three-month period are
  derived from year-to-date totals (Q4 = full year − nine months) and marked `derived: true`.
  Per-share values and diluted shares are never derived, so Q4 `eps_diluted` is usually `null`.
- **Missing** values are `null`, never zero. Margins and growth are percents; growth compares with the
  same period a year earlier and is `null` when that value is not positive.
- `free_cash_flow` = operating cash flow − capital expenditure (`derived: true`).
- **Valuation** uses the latest stored daily close (no market-data call) and the last four
  consecutive quarters. Shares are the cover-page count (else the balance-sheet count), adjusted for
  splits between `shares_date` and `price_date`. `pe` and `price_to_fcf` are `null` when the trailing
  result is not positive or no price is stored.
- SEC registrants without financial statements (funds) return `200` with empty `periods`.

### `GET /fundamentals/{symbol}/filings`

10-K, 10-Q and 8-K filings (with amendments), newest first. `items` are the 8-K item numbers
(`2.02` = results of operations). `url` opens the filing on sec.gov.

```json
{"symbol": "NVDA", "cik": 1045810, "source": "sec", "fetched_at": "...",
 "filings": [{"accession": "0001045810-26-000075", "form": "10-Q", "filed": "2026-08-26",
              "report_date": "2026-07-26", "accepted_at": "2026-08-26T20:36:00Z", "items": [],
              "url": "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000075/nvda-20260726.htm"}]}
```

## Valuation

Model estimates from SEC financials, the latest stored daily close and the given assumptions. Nothing
is stored: the same data and assumptions always give the same result. Not price targets.

### `GET /valuation/{symbol}`

Optional query parameters (each left out takes its default; rates are percents, up to 2 decimals):

| Parameter | Default | Allowed |
|---|---|---|
| `growth` | 3-year revenue CAGR kept within 0–20; 5 without three years of revenue | −50 to 100 |
| `high_growth_years` | 5 | 1 to 15 (whole) |
| `fade_years` | 5 | 0 to 15 (whole) |
| `discount_rate` | 9 | 1 to 30 |
| `terminal_growth` | 2.5 | −5 to 5, and below `discount_rate` |

An invalid value is `422 {"error": "invalid_request", "fields": ["query.<name>"]}`; terminal growth
not below the discount rate (given or default) is reported on `query.terminal_growth`.

```json
{
  "symbol": "NVDA", "name": "NVIDIA CORP", "currency": "USD",
  "price": "180.0000", "price_date": "2026-11-25",
  "shares": {"reported": {"value": "24100000000", "concept": "EntityCommonStockSharesOutstanding", ...},
             "date": "2026-08-21", "split_adjusted": "24100000000"},
  "base_cash_flow": {"value": "127006000000", "basis": "ttm", "end": "2026-07-26"},
  "net_cash": {"value": "-10923000000", "end": "2026-07-26", "cash": {...}, "debt": {...}},
  "assumptions": {"growth": "20", "high_growth_years": 5, "fade_years": 5,
                  "discount_rate": "9", "terminal_growth": "2.5"},
  "defaults": {...}, "limits": {"growth": {"min": "-50", "max": "100"}, ...},
  "dcf": {"per_share": "217.78", "upside": "20.99", "enterprise_value": "...", "equity_value": "...",
          "terminal_value": "...", "terminal_present_value": "...",
          "years": [{"year": 1, "growth": "20.00", "cash_flow": "...", "present_value": "..."}]},
  "unavailable": null,
  "scenarios": [{"name": "bear", "growth": "15", "per_share": "166.26", "upside": "-7.63"}, ...],
  "sensitivity": {"discount_rates": ["7", "8", "9", "10", "11"],
                  "terminal_growths": ["1.5", "2.0", "2.5", "3.0", "3.5"],
                  "per_share": [["277.13", ...], ...]},
  "reverse_dcf": {"implied_growth": "16.12", "revenue_cagr_3y": "100.05",
                  "revenue_cagr_5y": "66.90", "fcf_cagr_3y": null},
  "relative": {
    "pe": {"current": "22.49", "median": "47.75", "low": "37.98", "high": "51.27",
           "implied_per_share": "382.15"},
    "price_to_fcf": {...},
    "years": [{"fiscal_year": 2026, "end": "2026-01-25", "price": "187.6700",
               "market_cap": "4560381000000", "pe": "37.98", "price_to_fcf": "47.17"}]
  },
  "source": "sec", "fetched_at": "2026-11-26T01:00:00Z", "computed_at": "2026-11-26T01:00:05Z"
}
```

- **DCF**: free cash flow grows at `growth` for `high_growth_years`, fades linearly to
  `terminal_growth` over `fade_years`, then grows at `terminal_growth` forever. Year-end cash flows
  are discounted at `discount_rate`. Equity value = enterprise value + `net_cash`; per share divides
  by `shares.split_adjusted` (the reported count moved to `price_date` across splits).
- `base_cash_flow` is the trailing twelve months (`basis: "ttm"`) when four consecutive quarters
  exist, else the last fiscal year (`"annual"`).
- `net_cash` = cash − long-term debt from the latest balance sheet; a part not reported is `null`
  and left out. With neither reported, `net_cash` is `null` and equity value equals enterprise value.
- `dcf` is `null` with `unavailable` = `no_shares`, `no_cash_flow` or `negative_cash_flow`; then
  `scenarios` is empty and `sensitivity` and `implied_growth` are `null`. Relative values remain.
- **Scenarios**: bear and bull move `growth` by ∓5 points; everything else is unchanged.
- **Sensitivity**: rows are terminal growth (±1 point), columns the discount rate (±2 points); cells
  where terminal growth is not below the rate are `null`.
- `upside` is percent versus `price`; `null` without a stored price.
- **Reverse DCF**: `implied_growth` is the `growth` at which the per-share value equals `price`, other
  assumptions as given; `null` outside −50 to 100 or without a price. CAGRs compare fiscal years.
- **Relative**: for each of the last ten fiscal years, market cap = the last close on or up to a week
  before the year end × the latest share count filed by that annual report, adjusted for splits
  between the two dates. Multiples are `null` for losses or missing values. `current` is the trailing
  P/E and P/FCF from `/fundamentals`; `implied_per_share` applies the historical median to trailing
  results.

### `GET /valuation/{symbol}/peers?symbols=AMD&symbols=AVGO`

1–5 symbols; duplicates and the company itself are ignored. Peers' prices and filings are loaded when
not yet stored (this uses provider quota). A peer that cannot be loaded has `error` set to its code.

```json
{"symbol": "NVDA", "computed_at": "...",
 "peers": [{"symbol": "AMD", "name": "ADVANCED MICRO DEVICES INC", "price": "120.0000",
            "price_date": "2026-11-25", "market_cap": "...", "pe": "40.12", "price_to_fcf": "35.50",
            "error": null}],
 "pe": {"median": "40.12", "implied_per_share": "321.07"},
 "price_to_fcf": {"median": "35.50", "implied_per_share": "187.09"}}
```

`implied_per_share` applies the peers' median multiple to the company's trailing results.

## Forecast

Distributions of future prices from statistical models fitted to stored daily closes. They describe
uncertainty, not a predicted price. `validated` is true only when the latest backtest validated the
model at that horizon (see Backtest).

### `GET /forecast/{symbol}?model=garch&horizon=30&paths=10000&target=180`

| Parameter | Default | Allowed |
|---|---|---|
| `model` | `garch` | `garch`, `gbm`, `bootstrap`, `random_walk` |
| `horizon` | `30` | `7`, `30`, `90`, `180` trading days |
| `paths` | `10000` | 1,000 to 100,000, in steps of 1,000 |
| `target` | none | a positive price, up to 4 decimals |

```json
{
  "symbol": "NVDA", "model": "garch", "used_model": "garch", "fallback": null,
  "horizon": 30, "paths": 10000, "seed": 4823019348120934,
  "price": "152.5500", "data_from": "2021-11-30", "data_as_of": "2026-11-30",
  "statistics": {"observations": 1254, "mean_daily_return": "0.1232", "annual_volatility": "53.33",
                 "rolling_volatility_21d": "124.78", "rolling_volatility_63d": "75.42",
                 "skewness": "0.55", "excess_kurtosis": "6.61", "max_drawdown": "65.61",
                 "current_drawdown": "36.24", "outliers": 4, "gaps": 0},
  "parameters": {"mu": 0.001874, "sigma": 0.033595, "omega": 2.0e-05, "alpha": 0.0591,
                 "beta": 0.9244, "nu": 5.847, "persistence": 0.9835, "half_life": 41.65, ...},
  "quantiles": {"p5": "88.6192", "p25": "128.6363", "p50": "161.1930", "p75": "202.3343", "p95": "289.4314"},
  "bands": [{"day": 1, "p5": "...", "p25": "...", "p50": "...", "p75": "...", "p95": "..."}],
  "expected_return": "12.72", "volatility": "105.54",
  "probability_of_loss": "43.36", "downside_probability": "31.36", "var": "41.91", "cvar": "51.62",
  "max_drawdown": {"p50": "25.22", "p95": "52.11"},
  "target": {"price": "200", "end_probability": "26.18", "touch_probability": "41.15"},
  "validated": false, "source": "tiingo", "created_at": "2026-12-01T13:38:09Z"
}
```

- **Data**: daily log returns of adjusted closes over the five years up to `data_as_of` (the data
  cut-off; at least 251 closes, else `422 insufficient_history`). `price` is the last close. The
  forecast uses stored closes only; the app requests it after the stock page has loaded prices.
- **Models**: `random_walk` (normal, zero drift, historical volatility); `gbm` (normal, historical
  mean and volatility); `bootstrap` (historical returns resampled); `garch` (GARCH(1,1) with Student-t
  innovations, fitted by maximum likelihood). `parameters` are daily and per unit, at full precision.
- **Fallback**: when GARCH cannot be fitted (no convergence, not stationary, flat prices), GBM is used
  and named: `used_model: "gbm"`, `fallback: "garch_fit_failed"`. No other result is substituted.
- **Outputs** (percents): quantiles of the price on the last day and, in `bands`, on every day;
  `expected_return` is the mean simple return; `volatility` the annualised spread of simulated returns;
  `probability_of_loss` ending below `price`; `downside_probability` ending 10% or more below it;
  `var` / `cvar` the 95% value at risk and expected shortfall of the horizon return (losses, positive);
  `max_drawdown` the median and 95th percentile of the deepest fall within each path.
- **Target**: `end_probability` is ending at or beyond the target on the last day (above or below
  `price`, by the target's side); `touch_probability` is reaching it on any day. Touch ≥ end.
- **Stored runs**: each security, model, horizon, path count and `data_as_of` is simulated once and
  stored with its seed and parameters (`forecasts` table, insert-only). Asking again returns the stored
  run; a new close creates a new run and keeps the old one. A target re-runs the stored simulation
  (same parameters and seed, so the same paths). Other horizons on the same data reuse the fit.
- `seed` is below 2^53, so it is exact as a JSON number.

### `GET /forecast/{symbol}/backtest` and `POST /forecast/{symbol}/backtest`

Walk-forward backtest of every model. `POST` starts one on the latest stored closes and returns `202`
with `status: "running"` (or the existing run when one on the same closes is running or complete);
it finishes in the background in about a minute. `GET` returns the latest complete run and scores any
stored forecast whose horizon has passed.

```json
{
  "symbol": "NVDA", "status": "complete", "current": true, "source": "tiingo",
  "run": {
    "version": "1", "seed": 469582653432452, "paths": 2000, "step": 21,
    "data_from": "2011-12-02", "data_as_of": "2026-12-01",
    "first_origin": "2016-12-01", "split_on": "2021-12-03", "last_origin": "2026-11-11",
    "origins": 120, "fallbacks": 0,
    "horizons": [{
      "horizon": 30, "selected": "random_walk",
      "models": [{
        "model": "garch", "validated": true,
        "validation": {"count": 59, "crps": "9.06", "...": "..."},
        "test": {"count": 59, "mae": "14.53", "rmse": "18.08", "crps": "10.31", "brier": "0.2493",
                 "coverage_50": "40.68", "coverage_90": "91.53", "directional_accuracy": "61.02"}
      }]
    }],
    "started_at": "2026-12-02T11:53:36Z", "finished_at": "2026-12-02T11:54:21Z"
  },
  "live": []
}
```

- **Status** of the latest attempt: `none`, `running`, `complete` or `failed` (a run still running
  after 30 minutes was interrupted and is marked failed). `run` is the latest complete run, possibly
  on older closes (`current: false`).
- **Method**: an origin every `step` (21) trading days over the ten years before `data_as_of`, each
  with at least a year of closes before it. At each origin every model is fitted to the five years of
  closes up to it only, simulated with `paths` paths (the same seed for every model), and scored at
  7, 30, 90 and 180 trading days against the close that followed.
- **Periods**: origins before `split_on` are validation, from it on test. Validation forecasts whose
  outcome is after `split_on` are left out.
- **Metrics** (simple returns in percent; errors in percentage points): `mae` / `rmse` of the median
  forecast; `crps` of the whole distribution (lower is better); `brier` of the probability of loss
  (0 to 1); `coverage_50` / `coverage_90` the share of outcomes inside the 25–75% and 5–95% ranges;
  `directional_accuracy` the share on the median's side of zero (null for `random_walk`).
- **`selected`** (validation): starting from `random_walk`, a more complex model (`gbm`, `bootstrap`,
  `garch`, in that order) replaces the chosen one only when its CRPS is lower by more than two standard
  errors, counting `count × min(1, step / horizon)` independent outcomes.
- **`validated`** (test): at least 10 independent outcomes, `coverage_90` within two binomial standard
  errors of 90%, and CRPS no worse than `random_walk`.
- **`live`**: stored forecasts (`GET /forecast`) whose horizon has passed, re-simulated from their seed
  and scored against the actual close, per model and horizon.
- Every run is kept (`backtests`) with its settings, NumPy and SciPy versions and every score.

## Strategies

### `GET /strategies/{symbol}?years=5&mode=staged&months=12&fee=3&slippage=0.05&dip=10`

| Parameter | Default | Allowed |
|---|---|---|
| `years` | `5` | `1`, `3`, `5`, `10` (stored closes must cover the period) |
| `mode` | `staged` | `staged`, `full`, `monthly` (how the money arrives; see below) |
| `months` | `12` | `6`, `12`, `24`: months over which `staged` DCA buys |
| `monthly` | `500` | `monthly` mode: amount per month, above 0 and up to 100,000, 2 decimals |
| `fee` | `3` | 0 to 100 per trade, in the security's currency, up to 2 decimals |
| `slippage` | `0.05` | 0 to 5 percent, up to 2 decimals |
| `dip` | `10` | 1 to 90 percent, up to 1 decimal |

```json
{
  "symbol": "NVDA", "currency": "USD", "years": 5, "mode": "staged", "months": 12,
  "monthly": null, "contributed": "10000.00", "tranche": "20.00",
  "fee": "3", "slippage": "0.05", "dip": "10",
  "data_from": "2021-12-01", "data_as_of": "2026-12-01",
  "strategies": [
    {"strategy": "buy_and_hold", "final_value": "50011.45", "contributed": "10000.00",
     "invested": "10000.00", "trades": 1, "costs": "8.00", "total_return": "400.11",
     "annual_return": "37.99", "max_drawdown": "65.35", "sharpe": "0.86", "sortino": "1.35",
     "cvar": "6.92"},
    {"strategy": "dca", "...": "..."},
    {"strategy": "dip_buying", "...": "..."}
  ],
  "source": "tiingo"
}
```

- **Funding** (every strategy in a response receives `contributed` in total):
  - `staged`: 10,000 on the first day; `dca` buys equal amounts on the first trading day of each of
    the first `months` months.
  - `full`: 10,000 on the first day; `dca` buys equal amounts in every month of the period
    (`months` = 12 × `years`).
  - `monthly`: `monthly` arrives on the first trading day of each of 12 × `years` months. `dca`
    buys it on arrival; `dip_buying` saves it and buys with all saved cash after each dip;
    `buy_and_hold` is the reference that gets the same total on the first day.
- `buy_and_hold` invests everything on the first day. `dip_buying` buys when the close is `dip`
  percent below the highest close since the last buy (or the start): `tranche` percent of the
  capital each time, or all saved cash in `monthly` mode. Buys only, on adjusted closes (dividends
  reinvested), deciding each day from closes up to that day.
- Every buy pays `fee` and `slippage` (a price that much above the close); `costs` is their total.
  Fractional shares; idle cash earns nothing; holdings are valued at the last close without selling
  costs. A staged plan longer than the period leaves the rest in cash (`invested` shows it).
- Percents: `total_return` of `contributed`; `annual_return` money-weighted (the IRR of the deposits
  and the final value; the CAGR when all money arrives on the first day); `max_drawdown`, `sharpe`,
  `sortino` (annualised, zero risk-free rate, null when undefined) and `cvar` (mean daily loss on the
  worst 5% of days) from daily time-weighted returns, so deposits do not count as gains.
- Results are computed on request and not stored: the same closes and parameters give the same result.
- Survivorship bias: the security is one that is still listed today, which flatters past results.

## Portfolio

One personal portfolio. Holdings, cash and gains are replayed from the transactions on every request
and never stored, so an edit or deletion updates everything. Nothing here places trades.

- **Base currency**: `AUD` by default; changeable (`PATCH /portfolio {"base_currency": "USD"}`, 204)
  only while there are no transactions, because each trade records its rate to the base currency.
- **Trades** (`buy`, `sell`) are in the security's currency with `fx_rate` = base currency per unit of
  it on the trade date (required unless the currencies are the same). Cash is held in the base
  currency: a purchase is paid from it at that rate, a sale is paid into it. **Deposits** and
  **withdrawals** have only `amount`, in the base currency. Cash may go negative when purchases exceed
  recorded deposits; it is shown as it is.
- **Average cost method**: a sale removes shares at the average cost held (fees included), so it
  changes neither the average nor the remaining cost. Realised gains in the base currency use the
  purchase and sale rates, so they include exchange-rate gains.
- **Splits** stored with the prices change the share count of earlier purchases, not their cost.
  Dividends are not recorded.

### `GET /portfolio`

Example from the test suite's sample prices:

```json
{
  "base_currency": "AUD", "transactions": 3,
  "holdings": [
    {"symbol": "AMD", "name": "AMD Inc", "currency": "USD", "quantity": "20",
     "average_cost": "95.0000", "cost": "1900.00", "cost_base": "2850.00",
     "price": "106.6600", "price_date": "2026-11-13", "value": "2133.20", "value_base": "3413.12",
     "gain": "233.20", "gain_pct": "12.27", "gain_base": "563.12", "weight": "31.14"},
    {"symbol": "NVDA", "...": "..."}
  ],
  "totals": {"holdings_value": "5919.68", "cash": "5042.50", "cash_weight": "46.00",
             "total_value": "10962.18", "cost": "4957.50", "gain": "962.18", "gain_pct": "19.41",
             "realized": "0.00", "deposited": "10000.00"},
  "fx_rates": [{"currency": "USD", "rate": "1.6", "as_of": "2026-11-13",
                "entered_at": "2026-11-26T01:00:00Z"}],
  "fx_missing": [],
  "risk": {"observations": 261, "data_from": "2025-11-13", "data_as_of": "2026-11-13",
           "volatility": "7.48", "max_drawdown": "8.86", "var": "0.65", "var_amount": "71.60",
           "cvar": "0.66"},
  "risk_unavailable": null,
  "concentration": {"largest": "31.14", "largest_symbol": "AMD", "effective_holdings": "1.95"},
  "prices_as_of": "2026-11-13",
  "source": "tiingo"
}
```

- `holdings`: open positions, largest base value first. `price` is the last stored daily close
  (synced first when stale) with its `price_date`. `*_base` amounts are in the base currency: costs at
  the purchase rates, values at the current rate from `fx_rates`. Without a current rate for a
  holding's currency, its `value_base`, `gain_base` and `weight` are null, the currency is listed in
  `fx_missing`, and the totals that need it are null. Percents: `gain_pct` of cost, `weight` of
  `total_value`.
- `risk`: today's holdings at today's weights (cash earns nothing) over the past year of common
  adjusted closes: annualised `volatility`, `max_drawdown`, one-day historical `var` (95%) in percent
  and `var_amount` in the base currency, `cvar` (mean loss on the worst 5% of days). Exchange-rate
  changes are not included. Null with `risk_unavailable` = `prices_missing`, `fx_rate_missing`,
  `insufficient_history` (fewer than 60 common returns) or `no_value` (total value not above zero).
- `concentration`: the largest holding's share of the total value, and the effective number of
  holdings (1 / sum of squared holding shares; n for n equal holdings).

### `PUT /portfolio/fx/{currency}`

`{"rate": "1.6", "as_of": "2026-11-13"}` → the stored rate. Base currency per unit of `currency`
(3 upper-case letters), entered by the user; one current rate per currency. Rates are cleared when the
base currency changes.

### Transactions

| Method | Path | |
|---|---|---|
| `GET` | `/portfolio/transactions` | `{"base_currency": "AUD", "transactions": [...]}`, newest first |
| `POST` | `/portfolio/transactions` | Record one; `201`, or `200` with the first one for a repeated `request_id` |
| `PUT` | `/portfolio/transactions/{id}` | Replace its fields (same body without `request_id`) |
| `DELETE` | `/portfolio/transactions/{id}` | `204` |

```json
{"request_id": "m4x2a9-k3j8d0q1", "kind": "buy", "trade_date": "2026-01-05", "symbol": "NVDA",
 "quantity": "10", "price": "140", "fee": "5", "fx_rate": "1.5"}
```

```json
{"id": 2, "kind": "buy", "trade_date": "2026-01-05", "symbol": "NVDA", "quantity": "10",
 "price": "140", "fee": "5.00", "amount": null, "currency": "USD", "fx_rate": "1.5",
 "cash_change": "-2107.50", "created_at": "2026-11-26T01:00:00Z",
 "updated_at": "2026-11-26T01:00:00Z"}
```

- `request_id`: 8–64 characters `A–Z a–z 0–9 _ -`, chosen by the client once per new transaction, so
  a retried request records it once. It is unique within the user's portfolio.
- Limits: `quantity` above 0 with up to 8 decimals; `price` above 0 with up to 6; `fee` 0 or more
  with up to 2 (default 0); `amount` above 0 with up to 2; `fx_rate` above 0 with up to 8.
  `trade_date` is the market date, not after today in New York.
- Every change is checked by replaying all transactions: one that leaves a sale of more shares than
  held at its date (`409 insufficient_shares`) is not saved.
- `cash_change`: the effect on cash in the base currency.

### `POST /portfolio/scenario`

What adding to one stock at lower prices does to its cost, cash and risk. Stateless: it never reads or
changes the recorded portfolio. One currency throughout (the stock's); fractional shares; no fees.

```json
{"price": "100", "budget": "10000", "shares": "10", "average_cost": "120", "cash": "5000",
 "steps": [{"price": "90", "amount": "2000"}, {"price": "80", "amount": "2000"}],
 "max_exposure": "50", "min_cash": "1000"}
```

```json
{
  "steps": [
    {"price": "90", "amount": "2000", "invested": "2000.00", "limited_by": null,
     "after": {"shares": "32.22222222", "average_cost": "99.3103", "cash": "3000.00"},
     "exposure": "29.00"},
    {"price": "80", "...": "..."}
  ],
  "levels": [
    {"price": "80.0000", "change": "-20.00", "outcomes": {
      "hold": {"shares": "10", "average_cost": "120.0000", "cash": "5000.00", "value": "800.00",
               "gain": "-400.00", "exposure": "8.00"},
      "plan": {"shares": "57.22222222", "average_cost": "90.8738", "cash": "1000.00",
               "value": "4577.78", "gain": "-622.22", "exposure": "45.78"},
      "now": {"shares": "50", "average_cost": "104.0000", "cash": "1000.00", "value": "4000.00",
              "gain": "-1200.00", "exposure": "40.00"}}},
    {"...": "..."}
  ]
}
```

- Inputs: today's `price`; `budget` (the base of the exposure limit); the initial position (`shares`,
  `average_cost`, required when `shares` is above 0); `cash` available; 1–5 `steps` (target prices
  below `price`, all different, with the amount to invest at each); `max_exposure` (percent of the
  budget, default 100); `min_cash` (a reserve never spent, default 0).
- Each purchase is limited by the cash above the reserve and by the exposure limit (position value at
  the purchase price as a share of `budget`); `limited_by` says which limit cut it.
- `levels`: today's price, each target, then half the lowest price. The price is assumed to fall
  through each level, so at a level every step at that price or above has been bought. `hold` buys
  nothing; `plan` buys at each target; `now` buys all the planned amounts at today's price. `gain` is
  value minus cost: negative values are the potential loss. `exposure` is percent of the budget.

## Research assistant

A chat assistant that answers with the tools below, never from memory. Every tool reads data through
the services above; none changes recorded data or places trades. The model is any OpenAI-compatible
chat completions server (`LLM_BASE_URL`, `LLM_MODEL`, optional `LLM_API_KEY`); a local Ollama needs
no key and costs nothing.

### `POST /agent/chat`

```json
{"conversation_id": null, "request_id": "m3x9k2-4f8a1c0d2e", "message": "What did NVDA close at?", "language": "en"}
```

`conversation_id: null` starts a conversation (titled with the start of the question). `request_id`
(8–64 of `A–Z a–z 0–9 _ -`) is chosen by the client: the question is stored once, and a resent request
answers `409 duplicate_request`. `message` is 1–4,000 characters; `language` is `en` or `zh`.
Errors before the answer starts (`llm_not_configured`, `ai_budget_exceeded`, `duplicate_request`,
`conversation_not_found`) are ordinary JSON error responses.

The answer is a stream of server-sent events (`text/event-stream`):

| Event | Data |
|---|---|
| `start` | `{"conversation_id": 7, "question": <message>}` — the stored question |
| `tool` | `{"name": "get_stock_quote"}` — a tool call starts |
| `tool_result` | `{"name", "arguments", "error", "card", "sources"}` — see below |
| `delta` | `{"text": "NVDA closed at "}` — answer text as it is written |
| `done` | `<message>` — the stored answer |
| `error` | `{"error": "internal_error"}` — an unexpected failure; nothing more follows |

Closing the connection stops the answer; what was written is stored with `status: "stopped"`.
A failure of the model server is stored with `status: "failed"`, `error: "llm_unavailable"`. A
connection that fails before any output is retried once; a tool whose data provider is temporarily
unavailable is retried once.

A message:

```json
{
  "id": 8, "role": "assistant", "status": "complete", "error": null,
  "content": "NVDA closed at **$157.00** on 2026-11-25, up 0.64%.",
  "tools": [
    {
      "name": "get_stock_quote", "arguments": {"symbol": "nvda"}, "error": null,
      "card": {"type": "quote", "symbol": "NVDA", "name": "NVIDIA Corp", "currency": "USD",
               "close": "157.0000", "date": "2026-11-25", "change_pct": "0.64", "...": "..."},
      "sources": [{"tool": "quote", "source": "tiingo", "symbol": "NVDA", "as_of": "2026-11-25"}]
    }
  ],
  "unsupported": [],
  "model": "gemma4:12b", "input_tokens": 150, "output_tokens": 30, "cost": "0.000000",
  "created_at": "2026-11-26T01:00:00Z"
}
```

- `tools[].error` is a machine code: a service error (`symbol_not_found`, `insufficient_history`, …),
  `invalid_arguments` (the model's arguments failed the input schema; the model is told why),
  `unknown_tool`, or `tool_failed` (an unexpected error, logged). The model receives the same code.
- `card` is what the app draws (`quote`, `valuation`, `forecast` with its bands, `portfolio`), or null.
- `unsupported`: numbers in the answer that no tool result of the conversation and no question
  contains, at the precision written (thousands, millions, billions, 万 and 亿 are recognised;
  integers below 10 are not checked). A number the model computed itself is listed here.
- `cost` is US dollars: `input_tokens × LLM_INPUT_PRICE + output_tokens × LLM_OUTPUT_PRICE`, per
  million tokens.

An answer runs at most `LLM_MAX_TOOL_ROUNDS` (6) rounds of tool calls; the last round offers no tools,
so the model must answer with what it has. Each request sends the system prompt, the tool schemas and
the newest earlier messages that fit in `LLM_HISTORY_TOKENS` (3,000, estimated) — earlier tool data is
not resent.

### Tools

| Tool | Arguments | Returns |
|---|---|---|
| `get_stock_quote` | `symbol` | Last daily close, its date and change, 52-week range |
| `get_stock_history` | `symbol`, `range` (`1M`…`MAX`, default `1Y`) | First and last close, adjusted change in percent, highest and lowest close |
| `get_company_financials` | `symbol`, `period` (`annual`/`quarterly`) | The last four periods: revenue, net income, EPS, cash flows, cash, debt, margins and growth, each period's filing; P/E and P/FCF |
| `get_company_filings` | `symbol` | The latest ten SEC filings with items and links |
| `get_valuation` | `symbol`, optional `growth`, `high_growth_years`, `fade_years`, `discount_rate`, `terminal_growth` | DCF value per share and upside, scenarios, reverse-DCF implied growth, historical P/E and P/FCF |
| `get_price_forecast` | `symbol`, `horizon_days` (7/30/90/180), optional `target_price` | Price percentiles, probability of a loss and of a 10% fall, VaR/CVaR, end and touch probability of the target, `validated` |
| `get_model_performance` | `symbol` | The latest backtest: selected and validated models per horizon |
| `get_portfolio` | none | Holdings, cash, gains, risk, concentration, missing exchange rates |
| `simulate_position_strategy` | `symbol`, `cash`, `targets` [{`price`, `amount`}], optional `max_exposure_pct`, `min_cash` | `POST /portfolio/scenario` from today's close and the recorded holding |

### Conversations and usage

| Request | Response |
|---|---|
| `GET /agent/conversations` | `{"conversations": [{"id", "title", "updated_at"}]}`, most recent first |
| `GET /agent/conversations/{id}` | `{"id", "title", "updated_at", "messages": [<message>]}` |
| `DELETE /agent/conversations/{id}` | `204` |
| `POST /agent/conversations/{id}/retry` `{"language": "en"}` | Deletes the last answer and streams a new one (same events; `start.question` is null) |
| `GET /agent/usage` | `{"model", "month": {"answers", "input_tokens", "output_tokens", "cost"}, "total": {...}, "monthly_token_budget", "input_price", "output_price"}` |

`month` is the current calendar month in UTC. With `LLM_MONTHLY_TOKEN_BUDGET` set, new questions and
retries answer `429 ai_budget_exceeded` once the month's input and output tokens reach it.

### Evaluation

`make eval` asks the questions in `backend/app/agent/eval_cases.json` with the configured model and
real data. A case passes when the answer completes, calls the expected tools, mentions what it must
(for example that a forecast is not validated) and has no `unsupported` numbers.

## Reports and alerts

A background worker (`python -m app.worker`, the `worker` service) runs every minute. For the latest
NYSE session whose closing data is ready (18:00 New York; weekends and exchange holidays are not
sessions), once per user, for every stock in that user's watchlist, portfolio and alerts (shared
prices, forecasts and filings are fetched and computed once):

1. sync daily prices; a stock whose last close is not that session's is *stale*;
2. for current stocks: the 30-day GARCH forecast (a stored run when the data is unchanged), scoring of
   matured forecasts, and SEC filings;
3. check the enabled alerts against current data only;
4. store the report, with a summary from the configured model (`LLM_*`) if there is one.

When no stock has a current close, the report is stored as `failed` (`data_not_updated`) and tried
again every 30 minutes, at most 6 times; it is never delivered. A complete report is delivered to the
inbox at the user's `daily_time` on the day it was finished (at once when that time has passed).

### `GET /reports`, `GET /reports/latest`, `GET /reports/{market_date}`

`GET /reports` lists the latest 30 (`market_date`, `status`, `error`, `stocks`, `finished_at`).
`/latest` is the latest complete report; `/{market_date}` (`YYYY-MM-DD`) any one:

```json
{
  "market_date": "2026-11-25", "status": "complete", "error": null, "stocks": 1,
  "finished_at": "2026-11-26T01:00:12Z",
  "data": {
    "market_date": "2026-11-25", "generated_at": "2026-11-26T01:00:10Z", "source": "tiingo",
    "stocks": [{
      "symbol": "NVDA", "name": "NVIDIA Corp", "currency": "USD", "close": "157.0000",
      "date": "2026-11-25", "change_pct": "0.64", "fresh": true,
      "forecast": {"horizon": 30, "model": "garch", "p5": "120.10", "p50": "158.20", "p95": "201.30",
                   "probability_of_loss": "46.10", "downside_probability": "17.92", "validated": false},
      "filings": [{"form": "8-K", "filed": "2026-11-23", "items": ["5.02"], "url": "https://..."}]
    }],
    "portfolio": null,
    "alerts": [3]
  },
  "summary": "- NVDA closed at $157.00 …", "summary_error": null, "summary_unsupported": [],
  "model": "gemma4:12b", "input_tokens": 812, "output_tokens": 95
}
```

- A stale stock has `fresh: false` and no forecast or filings; one that could not be loaded has
  `error` (a machine code). `forecast` is null with `forecast_error` when it cannot be computed.
- `filings`: filed after the previous complete report (the last 7 days for the first one); null when
  the company has no SEC registrant.
- `portfolio`: totals, volatility and the largest holding, or null without transactions.
- `alerts`: ids of the notifications this run created.
- `summary_error`: `llm_not_configured` or `llm_unavailable`; the report is complete without it.
  `summary_unsupported` are numbers in the summary that the data does not contain (see the assistant).
  The summary's tokens are recorded here, not in `/agent/usage`.

### Alerts

| Request | Response |
|---|---|
| `GET /alerts` | `{"alerts": [<alert>]}`, oldest first |
| `POST /alerts` `{"kind", "symbol", "threshold", "cooldown_days"}` | `201` with the alert |
| `PATCH /alerts/{id}` `{"enabled"?, "threshold"?, "cooldown_days"?}` | The alert; a new threshold starts a new crossing |
| `DELETE /alerts/{id}` | `204` |

An alert: `{"id", "kind", "symbol", "threshold", "cooldown_days", "enabled", "last_fired_on",
"created_at"}`. `cooldown_days` is 1–30 (default 1): it fires at most once in that many days.

| `kind` | `threshold` | Fires when |
|---|---|---|
| `price_above` / `price_below` | a price | the close crosses it (the previous close on the other side) |
| `change_pct` | percent, up to 100 | the day's change is at least this in either direction |
| `volatility` | percent, up to 1000 | 21-day annualised volatility rises to it |
| `drawdown` | percent, up to 100 | the close falls this far below the highest close |
| `downside` | percent, up to 100 | the 30-day probability of a 10% fall rises to it |
| `concentration` | percent, up to 100 | the largest holding's weight rises to it (no `symbol`) |
| `earnings` | none | a 10-K, 10-Q or earnings 8-K (item 2.02) is filed after the alert was created |

Risk alerts fire on the way up: the measure must drop below the threshold before it can fire again.

### Notifications

| Request | Response |
|---|---|
| `GET /notifications` | `{"notifications": [<notification>], "unread": 1}`, the latest 100 |
| `POST /notifications/read` | `204`: everything is read |
| `GET /notifications/settings` | `{"timezone": "Australia/Melbourne", "daily_time": "10:30:00", "language": "en", "report": true, "price": true, "risk": true, "earnings": true}` |
| `PUT /notifications/settings` | The same object; `timezone` is an IANA name, `daily_time` `HH:MM` |
| `POST /notifications/devices` `{"token": "ExponentPushToken[…]", "platform": "ios"}` | `201`, or `200` when known |
| `DELETE /notifications/devices/{token}` | `204` |

A notification: `{"id", "category", "payload", "url", "created_at", "read"}`. `category` is
`report`, `price`, `risk` or `earnings`; switching a category off in the settings stops new ones.
`url` is the app route it opens (`/report/2026-11-25`, `/stock/NVDA`, `/portfolio`). `payload` is
data; the app and push messages write the words:

- `{"type": "report", "date", "count"}`
- `{"type": "alert", "alert": <kind>, "alert_id", "symbol", "value", "threshold", "date"}` — for
  `concentration`, `symbol` is the largest holding
- `{"type": "earnings", "alert": "earnings", "alert_id", "symbol", "date", "form", "filed", "items",
  "filing_url", "revenue_growth", "earnings_growth"}` — growth of the latest quarter, year on year

Each notification is created once (a key per report date, or per alert and market date) and pushed
through Expo to every registered device, in the settings' `language`. A device Expo reports as gone
is removed.


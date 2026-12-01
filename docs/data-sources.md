# Data sources

## Tiingo — daily US stock and ETF prices

Plan: Tiingo Starter, personal key (`TIINGO_API_KEY`). Code: `backend/app/market/tiingo.py`.

| Use | Endpoint |
|---|---|
| Search | `GET /tiingo/utilities/search?query=` — filtered to active, `countryCode=US`, Stock/ETF |
| Security info | `GET /tiingo/daily/{ticker}` — name, exchange, description, listing dates |
| Daily prices | `GET /tiingo/daily/{ticker}/prices?startDate=&endDate=` — OHLCV, adjusted OHLCV, dividends, splits |

### Plan limits

Configured in `backend/app/core/config.py`, enforced by `UsageGuard` (`backend/app/market/quota.py`)
before every request, using the `provider_usage` table:

| Limit | Setting | Default | Window |
|---|---|---|---|
| Requests | `TIINGO_MAX_REQUESTS_PER_HOUR` | 50 | rolling hour |
| Requests | `TIINGO_MAX_REQUESTS_PER_DAY` | 1,000 | rolling 24 hours |
| Unique symbols | `TIINGO_MAX_SYMBOLS_PER_MONTH` | 500 | calendar month (UTC) |
| Bandwidth | `TIINGO_MAX_BYTES_PER_MONTH` | 1 GB | calendar month (UTC) |

Retries count as requests. A full history is about 1.8 MB for a symbol listed since 1999.

### When data is fetched

- **Prices** sync only when the last sync is older than the latest weekday 18:00 New York time
  (daily bars are final some time after the 16:00 close). App refreshes in between are served
  from Postgres with no provider call. Market holidays cost one extra call that finds no new bar.
- **Incremental**: from the last stored date (inclusive, to pick up revisions) to today, upserted on
  `(security_id, date)` — re-runs never duplicate.
- **Splits and dividends**: if a new bar has a split factor ≠ 1 or a dividend, Tiingo restates all
  earlier adjusted prices, so the full history is fetched again.
- **Validation**: bars with non-positive prices, high below low, or negative volume are rejected,
  logged and not stored.
- **Search** results are cached in memory for 24 hours per query.

If a limit is reached or Tiingo fails, stored data is served; only requests with nothing stored fail.

### Attribution and licensing

Prices are shown as "Daily close · date · Tiingo". Personal use under the Starter plan; commercial
display, redistribution and AI processing must be reviewed before release (PLAN.md Phase 11).

## SEC EDGAR — filings and financial statements

Free public API. SEC requires a User-Agent with the app name and a contact email
(`SEC_USER_AGENT`, e.g. `FinPilot you@example.com`). Code: `backend/app/fundamentals/sec.py`.

| Use | Endpoint |
|---|---|
| Ticker → CIK | `GET https://www.sec.gov/files/company_tickers.json` — cached in memory for 24 hours |
| Filing index | `GET https://data.sec.gov/submissions/CIK##########.json` — `filings.recent` (about the last 1,000 filings of all forms) |
| Financial facts | `GET https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json` — every XBRL value from every filing |

### Limits

SEC allows 10 requests per second. Our own caps, recorded in `provider_usage` as `sec`:
`SEC_MAX_REQUESTS_PER_HOUR` (600) and `SEC_MAX_REQUESTS_PER_DAY` (5,000). A company sync is one or
two requests.

### When data is fetched

- A company's filing index is checked when the last check is older than six hours.
- The facts file (several MB for large companies) is fetched on the first sync and again only while
  a periodic report (10-K, 10-Q) accepted in the two days before the last facts download may be
  missing from it (SEC publishes facts some time after the filing).
- Facts are replaced as a whole: the file contains every value from every filing, so restatements
  are kept as separate rows and nothing is duplicated. Filings are upserted by accession number.
- Concurrent requests for the same company sync once (row lock on `companies`).

If SEC fails or a cap is reached, stored data is served; only companies with nothing stored fail.

### What is stored and used

Only the concepts in `CONCEPT_UNITS` (`backend/app/fundamentals/metrics.py`), in USD, from 10-K,
10-Q and their amendments. Each metric lists concepts in order of preference because companies change
tags over time. Rules for periods, derivation and point-in-time use are in `metrics.py` and
`docs/api.md`.

### Attribution and licensing

SEC data is public. The app shows "SEC EDGAR" with the period, form and filing date.

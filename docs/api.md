# API

Base path: `/api/v1`. JSON only. Interactive docs at `/docs` outside production.

## Conventions

- **Errors** are always `{"error": "<code>"}` with a stable machine code; the client translates it.
  Request validation errors are `422 {"error": "invalid_request", "fields": [...]}`.
- **Decimals** (prices, changes, reported amounts) are JSON strings to keep exact precision, e.g. `"149.3000"`.
- **Dates**: `date` fields are exchange market dates (`YYYY-MM-DD`); `*_at` fields are UTC timestamps.
- **Symbols** are case-insensitive in requests and upper-case in responses. Allowed: `A–Z 0–9 . -`, 1–10 characters.

| Code | Status | Meaning |
|---|---|---|
| `invalid_request` | 422 | A parameter or body field is invalid |
| `invalid_symbol` | 422 | Symbol has invalid characters or length |
| `symbol_not_found` | 404 | The provider does not know the symbol, or it is not in the watchlist |
| `provider_unavailable` | 503 | The data provider failed and nothing is stored for this request |
| `provider_quota_exceeded` | 503 | A plan limit was reached and nothing is stored for this request |
| `provider_not_configured` | 503 | No provider API key is set and nothing is stored for this request |
| `company_not_found` | 404 | The symbol has no SEC registrant (e.g. most ETFs) |

When the provider fails but data is stored, endpoints return the stored data with `200`; its
`date` / `as_of` / `fetched_at` show how old it is.

## `GET /health`

| Status | Body |
|---|---|
| `200` | `{"status": "ok", "database": "ok", "version": "0.1.0"}` |
| `503` | `{"status": "degraded", "database": "unavailable", "version": "0.1.0"}` |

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

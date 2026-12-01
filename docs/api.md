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

# 0004 — Financial fundamentals from SEC filings

Date: 2026-11-30 · Status: Accepted

## Source: SEC XBRL company facts

Financial statements come from SEC's `companyfacts` API, not from a commercial fundamentals vendor.
It is free, primary (the companies' own filings) and every value carries the filing it came from, so
each number can be traced to the original report. `FilingsProvider` (`fundamentals/provider.py`)
keeps the source replaceable.

- Trade-off: only US filers that report in USD with XBRL (10-K/10-Q). Foreign private issuers
  (20-F, IFRS) and funds have no statements; the app hides the section for them.

## Store every reported value; choose at read time

`financial_facts` keeps one row per concept, period and filing. A value repeated or restated in later
filings is a new row. Reads pick, for each period, the latest value filed on or before the analysis
date (`metrics.point_in_time`). This answers both "what is the current figure" and "what was known
on date X" (needed by Phase 5 backtesting) from one table, and keeps amendments auditable.

Sync replaces a company's facts as a whole, because the SEC file always contains every value from
every filing. That is simpler than per-row upserts and cannot duplicate.

## Our own period rules instead of SEC's `fy`/`fp`

SEC's `fy`/`fp` fields label the filing, not the value: a 10-K tags its prior-year comparatives with
its own fiscal year. Periods are therefore defined by duration (annual 350–380 days, quarter 80–100
days), and labels come only from the filing whose report period ends on that date.

Quarters missing from filings (most Q4s, and Q2/Q3 cash flows, which 10-Qs report only year-to-date)
are derived by subtracting year-to-date totals with the same start date, and marked `derived`.
Per-share values are not additive and are never derived.

## Valuation from stored prices

P/E and P/FCF divide market cap by trailing-twelve-month net income and free cash flow. Market cap
uses the latest stored daily close and the latest reported share count, adjusted for splits since
that count. `fundamentals` reads `market_prices` directly and never calls the price provider; the app
requests fundamentals after the stock page has loaded its price.

- Market cap rather than EPS: TTM EPS needs a Q4 EPS, which cannot be derived.
- Not meaningful (null) for losses, as is common practice.

## Freshness

Filing index: checked when older than six hours (filings arrive at any time of day). Facts file
(several MB): fetched again only while a recent periodic report may be missing from it. A row lock on
the company makes concurrent first requests sync once.

## Shared quota guard

SEC requests go through the existing `UsageGuard`, so they are recorded in `provider_usage` with the
same rules. Monthly symbol and bandwidth limits became optional because SEC has none.

## Effects

- UX: a Financials section on the stock page with the latest period's metrics, a trend chart, and the
  filing timeline linking to sec.gov. The caption names period end, form, filing date and source.
  Missing values show "—", never zero. ETFs show no empty section.
- DX: pure, unit-tested math in `metrics.py`; real NVIDIA SEC responses are test fixtures;
  `pytest -m live` checks the real API with `SEC_USER_AGENT`.
- AX: every value names its XBRL concept and filing; rules are in `docs/api.md` and
  `docs/data-sources.md`.

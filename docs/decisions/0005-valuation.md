# 0005 — Valuation engine

Date: 2026-12-02 · Status: Accepted

## Computed on request, nothing stored

Valuation is a pure function of stored financials, the stored close and the assumptions. It takes
milliseconds, so `/valuation` recomputes it on every request instead of adding the `valuations` and
`valuation_assumptions` tables from PLAN §6. The same inputs always give the same output (Decimal
math, fixed iteration count), which meets "reproducible" without storage. `computed_at` records the
run time. Tables can be added when a later phase needs history (e.g. a saved thesis).

## One DCF shape: three stages

High growth for N years, a linear fade to terminal growth over M years, then Gordon growth. It covers
the "multi-stage" requirement with five numbers a user can read and edit, and the fade avoids the
cliff of a two-stage model. Cash flows are discounted from year ends (no mid-year convention), which
is simpler to verify by hand.

- Base cash flow: trailing twelve months when four consecutive quarters exist, else the last fiscal
  year. Negative or missing free cash flow means no DCF (`unavailable`), never a substituted value.
- Equity bridge: cash minus long-term debt, the two balance items Phase 2 extracts. Leases, minority
  interests and short-term borrowings are not included; a part not reported is left out and shown
  as `null`.
- Default growth: three-year revenue CAGR, limited to 0–20%. History alone (NVIDIA: 100%) gives
  unusable values; the limit and the editable field keep the default modest and visible. 5% applies
  without three years of revenue. Discount rate 9% and terminal growth 2.5% are common long-run
  defaults. All defaults are assumptions, shown and editable, not data.
- Scenarios move only the high-growth rate (∓5 points), so each differs by one visible number.

## Reverse DCF by bisection

Value per share rises with growth when the base cash flow is positive, so bisection over the allowed
growth range (−50% to 100%, 50 steps) finds the single solution without a numerical library.

## Historical multiples use what was known then

Each fiscal year's market cap uses the close at the year end and the share count filed by that annual
report, both as traded, moved across any split between their dates (`metrics.split_factor`, which now
works in both directions). This avoids mixing split-adjusted prices with unadjusted counts.

## Peers chosen by the user

SEC data has an industry code but no list of companies per industry, and a hand-made peer list would
be stale data. The user picks up to five peers; the list is kept on the device (AsyncStorage) until
accounts arrive (Phase 9). Loading a new peer may sync its prices and filings, so peers use a separate
endpoint and never slow down the main valuation.

## Effects

- UX: one Valuation section under Financials: bear/base/bull values with upside, editable assumptions
  with immediate validation, sensitivity grid, reverse DCF, historical multiples and peers. A caption
  names the cash-flow basis, run time and source and states these are estimates, not price targets.
- DX: model math is pure and unit-tested with hand-worked examples (`test_dcf.py`,
  `test_relative.py`); API tests use the real NVIDIA fixtures.
- AX: the API returns assumption limits and defaults, and every input names its source (concept,
  accession, period end).
- Trade-off: the app repeats the API's assumption rules to show errors without a round trip. The API
  sends the limits, so only "terminal growth below the discount rate" is duplicated.

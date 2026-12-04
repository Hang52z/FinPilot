# 0009 — Portfolio from recorded transactions

Date: 2026-12-04 · Status: Accepted

## Context

Phase 6 records real holdings, cash and risk, and adds a position scenario simulator. There is no
exchange-rate data source: the user chose to enter rates by hand for now. Holdings are US stocks priced
in USD; the base currency defaults to AUD.

## Decisions

- **Transactions are the only stored truth.** Holdings, average cost, cash and gains are replayed from
  them on every read (`portfolio/ledger.py`). PLAN lists a `positions` table; it is not created,
  because a stored copy could disagree with the transactions after an edit. Replaying a personal
  portfolio's transactions is cheap.
- **Every change is checked by replaying everything.** An edit or deletion that would leave a sale of
  more shares than held at its date is refused (`409 insufficient_shares`) and nothing is saved.
- **No duplicates.** The client sends a `request_id` per new transaction (unique in the table); a
  retried request returns the transaction first recorded with it.
- **Average cost method**, fees in the cost. Amounts are kept both in the trade currency and in the
  base currency at each trade's own rate, so base-currency gains include exchange-rate gains.
- **Exchange rates.** Each trade stores the rate of its day (required when the currencies differ).
  Current values use one rate per currency entered by the user with its date; without it, base
  values are null and the currency is listed as missing, never guessed. The base currency can change
  only before the first transaction, since recorded rates are relative to it.
- **Cash is one balance in the base currency.** A purchase is paid from it at the trade's rate, a sale
  pays into it. It may go negative when purchases exceed recorded deposits; it is shown as it is, so
  recording only trades still works.
- **Splits** come from the stored prices: they change the share count of earlier purchases, not
  their cost. Prices are the last stored daily close, synced through `MarketService` when stale.
- **Risk** holds today's weights over the past year of common adjusted closes (cash does not move):
  volatility, max drawdown, one-day historical VaR and CVaR, plus concentration (largest weight and
  effective number of holdings). It answers "how much would today's portfolio have moved" and does not
  include exchange-rate changes.
- **Position scenarios are stateless** (`POST /portfolio/scenario`): one currency, fractional shares,
  no fees. The price is assumed to fall through each target; purchases are limited by the cash above
  the reserve and by the maximum exposure. Hold, plan and all-now compare at today's price, each target
  and half the lowest price. The app prefills the recorded position but never changes it.

## Trade-offs

- Dividends are not recorded (not in the Phase 6 list); a dividend can be entered as a deposit.
- Current exchange rates are manual and can be stale; their date is shown next to them.
- One portfolio for the single account; Phase 9 adds owners and isolation.
- Concurrent edits are not locked: one user, and each change is validated against the whole history
  inside its own database transaction.

## Effects

- UX: the Portfolio tab shows total value, holdings, exchange rates, risk and transactions; a modal
  records, edits and deletes transactions; the stock page has a collapsible Position plan.
- DX: three pure, Decimal-exact modules (`ledger`, `risk`, `scenario`) with unit tests; one migration
  (`0006`) adds `portfolios`, `transactions` and `fx_rates`.
- AX: stable error codes (`insufficient_shares`, `fx_rate_required`, `invalid_date`,
  `portfolio_not_empty`, `same_currency`, `transaction_not_found`); `docs/api.md` documents every
  formula and null.

# AGENTS.md

Rules and facts for coding agents. Keep this file in sync with the code.

## Read first

1. This file.
2. [PLAN.md](PLAN.md) — product scope, phases, and the full agent workflow (§8) and Definition of Done (§9).
3. [docs/architecture.md](docs/architecture.md) and [docs/api.md](docs/api.md).
4. [docs/decisions/](docs/decisions/) — why things are the way they are.

**Current phase: 10 — Deployment & Personal Release (in progress: Android APK).** Do not start work from a later phase unless asked.

## Principles

- Clean as Linear / Apple Notes: no taglines, hint text, decorative labels or repeated information.
  If a screen needs explanatory text, change the layout instead. Never remove error feedback,
  accessibility labels, data sources, risk notices or legally required text.
- Every change must improve UX, DX and AX together; record any unavoidable trade-off in `docs/decisions/`.
- Do not break anything. YAGNI, KISS, DRY. No new dependency, table or module without a current need.
- Never fabricate data. No mock data outside tests.

## Commands (Docker-first)

| Task | Command |
|---|---|
| Start db + API + worker | `make up` |
| Add an account / new password | `make user` |
| `AUTH_SECRET` line for `.env` | `make secret` |
| Back up the database / prove it restores | `make backup` / `make restore-check` |
| All CI checks | `make check` |
| Backend checks | `make check-backend` (ruff, mypy, migration round-trip, pytest) |
| App checks | `make check-mobile` (eslint, prettier, tsc, jest, web build) |
| Web app | `make web` |
| Android APK (EAS, see README) | `make apk` |
| Assistant evaluation (real model) | `make eval` |
| New migration | `make migration m="..."` |

The app can also be checked on the host: `cd apps/mobile && npm run check`.
`make web` serves the web app at `http://localhost:8081` (or the next free port). With `ENV=development`
the API accepts `localhost`/`127.0.0.1` on any port; other environments allow only `CORS_ORIGINS`.

`apps/mobile` is one codebase for iOS, Android and web. Every change must work on all three;
use `Platform.OS` only for a real platform difference, never to hide a bug.
Add mobile packages with `npx expo install <pkg>` so versions match the Expo SDK.

## Module map

### Backend (`backend/app/`)

| Path | Responsibility |
|---|---|
| `main.py` | `create_app()`: middleware and routers. All routes live under `/api/v1`. |
| `core/config.py` | `Settings` from environment variables. The only place config is read. |
| `core/db.py` | `Base` for ORM models, `get_engine()`, `get_db()` session dependency. |
| `core/health.py` | `GET /api/v1/health`. |
| `core/errors.py` | `AppError` and the `{"error": "<code>"}` response contract. |
| `core/clock.py` | `get_clock`: the current time as a dependency tests replace. |
| `core/ratelimit.py` | `SlidingWindow` counters in the API process; `rate_limited`. |
| `auth/credentials.py` | Pure: scrypt password hashes, signed access tokens, refresh token hashes (standard library). |
| `auth/models.py` | `User`, `AuthSession` (rotating refresh token), `AuditEvent`. |
| `auth/service.py` | Sign-up, sign-in, refresh (reuse ends the session), sign-out, password change; `CurrentUser`; `audit`; `Guards` (login, sign-up and request limits). |
| `auth/router.py` | `/auth/*`; the web's refresh cookie; `require_user` and `limit_rate` (applied to every other router in `main.py`). |
| `auth/cli.py` | `make user` (add an account or set a new password) and `make secret`. |
| `account/service.py` | Export everything a user owns; delete the account (the database cascades). |
| `account/router.py` | `/account/export`, `DELETE /account`. |
| `market/provider.py` | `MarketDataProvider` protocol, data classes, market error codes, symbol rules. |
| `market/tiingo.py` | Tiingo implementation (the only file that knows Tiingo's API). |
| `market/quota.py` | `UsageGuard`: plan limits checked and recorded in `provider_usage`. |
| `market/sync.py` | Incremental, idempotent price sync; split/dividend full refresh; bar validation. |
| `market/service.py` | Use cases: search, stock, history, watchlist; freshness rule; stored-data fallback. |
| `market/router.py` | `/market/*` and `/watchlist` routes; dependencies `get_provider`, `get_clock`. |
| `fundamentals/provider.py` | `FilingsProvider` protocol, `Filing`/`Fact` data classes, form lists, `company_not_found`. |
| `fundamentals/sec.py` | SEC EDGAR implementation (the only file that knows SEC's API); ticker → CIK. |
| `fundamentals/metrics.py` | Pure financial math: point-in-time selection, annual/quarterly periods, margins, growth, TTM, valuation. |
| `fundamentals/sync.py` | Filing index upsert; facts replaced only when a new periodic report may be in them. |
| `fundamentals/service.py` | Use cases: fundamentals, filings; freshness rule; row lock; stored-data fallback. |
| `fundamentals/router.py` | `/fundamentals/*` routes; dependency `get_filings_provider`. |
| `valuation/dcf.py` | Pure math: three-stage DCF, reverse DCF (bisection), sensitivity grid, CAGR. |
| `valuation/relative.py` | Pure math: historical P/E and P/FCF at each fiscal year end, ranges, implied value. |
| `valuation/service.py` | Use cases: valuation with default or given assumptions; peer comparison. Stateless. |
| `valuation/router.py` | `/valuation/*` routes; query-parameter validation of assumptions. |
| `forecast/returns.py` | Pure math: log returns, rolling volatility, drawdowns, distribution and data-quality statistics. |
| `forecast/garch.py` | GARCH(1,1)-t maximum-likelihood fit; `FitError` when unusable. |
| `forecast/simulation.py` | Monte Carlo paths (random walk, GBM, bootstrap, GARCH), summary measures, target probabilities. |
| `forecast/fitting.py` | Fit a model to returns (GARCH → GBM fallback); rebuild it from stored parameters; data window. |
| `forecast/service.py` | Use case: fit, simulate, store an insert-only run; reuse stored runs; `validated` from the latest backtest. |
| `forecast/scoring.py` | Pure math: CRPS, Brier, coverage, MAE/RMSE, model selection and validation rules. |
| `forecast/walkforward.py` | Pure: rolling-origin backtest of every model; validation/test split without leakage. |
| `forecast/backtest.py` | Use cases: start and run backtests (background), score matured forecasts, report both. |
| `forecast/router.py` | `/forecast/{symbol}` and `/forecast/{symbol}/backtest`. |
| `strategies/backtest.py` | Pure: funding modes, benchmark strategies (buy and hold, DCA, dip buying) with fees and slippage; IRR and time-weighted risk. |
| `strategies/service.py` | Use case: replay the strategies on stored closes for a period. Stateless. |
| `strategies/router.py` | `/strategies/{symbol}`. |
| `portfolio/ledger.py` | Pure, Decimal: replay transactions (average cost, realised gains, cash, splits) in trade and base currency. |
| `portfolio/risk.py` | Pure: volatility, drawdown, VaR/CVaR of today's weights over past closes; concentration. |
| `portfolio/scenario.py` | Pure, Decimal: position scenarios (buy at targets within cash reserve and exposure limit). |
| `portfolio/service.py` | Use cases: record/edit/delete transactions (checked by replay), exchange rates, summary. |
| `portfolio/router.py` | `/portfolio`, `/portfolio/transactions`, `/portfolio/fx/{currency}`, `/portfolio/scenario`. |
| `agent/llm.py` | `LLMProvider` protocol; OpenAI-compatible streaming client (the only file that knows the wire format). |
| `agent/tools.py` | The read-only tools: Pydantic input schemas, adapters over the services, sources, app cards. |
| `agent/evidence.py` | Pure: numbers in an answer that no tool result or question contains. |
| `agent/prompt.py` | Pure: system prompt and the conversation history that fits the token budget. |
| `agent/service.py` | Use cases: store the question, run the tool loop (stop, retry), store the answer with tokens and cost; conversations, usage. |
| `agent/router.py` | `/agent/chat` and `/agent/conversations/{id}/retry` (server-sent events), conversations, usage; `get_llm`. |
| `agent/evaluation.py` | `make eval`: the questions in `eval_cases.json` against the configured model and real data. |
| `market/calendar.py` | Pure: NYSE trading days and holidays; the latest session whose close data is ready. |
| `alerts/rules.py` | Pure: when an alert fires (crossings, risk on the way up, new earnings filings, cooldown). |
| `alerts/service.py` | Use cases: alert rules; check them against a market day's observations. |
| `alerts/router.py` | `/alerts`. |
| `notifications/push.py` | `PushProvider` protocol; Expo push (the only file that knows Expo's API); message text en/zh. |
| `notifications/service.py` | Use cases: inbox, settings, push devices; `notify` creates and pushes a notification once. |
| `notifications/router.py` | `/notifications`, `/notifications/settings`, `/notifications/devices`. |
| `reports/service.py` | The daily job: sync, forecast, scoring, filings, alerts, report and summary; delivery at the user's time. |
| `reports/router.py` | `/reports`, `/reports/latest`, `/reports/{date}`. |
| `worker.py` | The background worker: every minute, for each user, the daily job and delivery (`python -m app.worker`). |

New business modules go in `backend/app/<module>/` (e.g. `market/`) with their own router,
models, schemas and service. No circular imports between modules. All financial math lives in the backend.

### App (`apps/mobile/`, iOS + Android + web)

| Path | Responsibility |
|---|---|
| `app/` | Routes only (Expo Router). `(tabs)/` holds the four tabs; `stock/[symbol].tsx` is the detail; `report/[date].tsx` is the daily report; `settings.tsx`, `account.tsx`, `transaction.tsx`, `conversations.tsx`, `notifications.tsx` and `alerts.tsx` are modals; `login.tsx` shows when signed out (`Stack.Protected` in `_layout.tsx`). |
| `components/` | Shared UI. `Screen` is the base container for every screen; `PageHeader` is the wide-window header. |
| `hooks/` | TanStack Query hooks, one per server resource; `useSession` for the signed-in session. |
| `services/api.ts` | The only place that calls `fetch` (`expo/fetch` for streams); sends the access token, renews it once on `401 unauthorized` (one refresh at a time) and signs out when renewal is refused. `ApiError.code` carries the backend error code. Server-sent events parser; `newRequestId`. |
| `services/session.ts` | The session: access token in memory, refresh token in the keychain (expo-secure-store; an HttpOnly cookie on the web), username in AsyncStorage. |
| `services/auth.ts` | Sign-in, sign-up, sign-out, password change, export, account deletion; username and password rules (mirror the API). |
| `services/market.ts` | Market and watchlist endpoints and their types. |
| `services/fundamentals.ts` | Fundamentals and filings endpoints and their types. |
| `services/valuation.ts` | Valuation and peer endpoints and their types. |
| `services/forecast.ts` | Forecast and backtest endpoints and their types. |
| `services/strategies.ts` | Strategy endpoint and its types. |
| `services/portfolio.ts` | Portfolio, transaction, exchange-rate and scenario endpoints and their types. |
| `services/agent.ts` | Assistant chat and retry streams, conversations, usage, and their types. |
| `services/notifications.ts` | Inbox, read, notification settings, and their types (payloads). |
| `services/alerts.ts` | Alert endpoints, kinds and groups. |
| `services/reports.ts` | Daily report endpoints and their types. |
| `features/market/` | Pure logic: formatting, error-code → message, chart path math. |
| `features/fundamentals/` | Pure logic: money/percent/period formatting, filing kinds, bar chart math. |
| `features/valuation/` | Pure logic: assumption validation (mirrors the API limits), rate/multiple formatting. |
| `features/forecast/` | Pure logic: fan chart geometry, target price parsing, parameter formatting. |
| `features/strategies/` | Pure logic: assumption validation (mirrors the API limits). |
| `features/portfolio/` | Pure logic: transaction and plan validation (mirror the API limits), New York dates, quantity and signed-money formatting. |
| `features/agent/` | Pure logic: the Markdown subset answers use; tool, source and error names. |
| `features/notifications/` | Pure logic: notification text from payloads; alert validation (mirrors the API limits). |
| `theme/` | Design tokens, `useTheme()`, `useLayout()` (wide vs phone) and `contentColumn`. Never hard-code colors, spacing, radius or widths. |
| `i18n/` | `en.ts` (source of truth, default) and `zh.ts`. Every UI string uses `t()`. |
| `public/` | Copied as-is into the web build (`_headers` for Cloudflare Pages). |

## Conventions

- **Python**: typed (`mypy --strict`), ruff-formatted, line length 100. Pydantic models for every request/response.
- **TypeScript**: strict, Prettier, `@/` imports from the app root.
- **Strings**: add a key to `i18n/en.ts` and `i18n/zh.ts` together; a test fails if keys differ.
- **API errors**: return stable machine codes, never user-facing prose. The client localizes.
- **Database**: one Alembic migration per change; must upgrade and downgrade cleanly. UTC everywhere,
  exact numeric types for money. Tables are created only by the phase that needs them.
- **Market data**: never call a provider from a route; go through `MarketService`. Show every price
  with its date and source; daily closes are never "real-time". Compute changes from adjusted prices.
- **Financial data**: every value carries the concept and filing (accession) it came from; report
  period (`end`) and filing date (`filed`) are separate fields. Use only facts filed on or before the
  date being analysed (`metrics.build_periods(..., as_of)`). Missing values stay `null`, never zero.
- **Valuation**: model math is pure, deterministic and in `valuation/`; no LLM. Results are estimates
  from visible assumptions, never presented as price targets. Rates in the API are percents.
- **Forecasts**: distributions, never a single predicted price. Runs are insert-only rows with seed,
  parameters, generation time and data cut-off. A model that cannot be fitted falls back visibly
  (`used_model`, `fallback`), never silently. Show `validated: false` forecasts as unvalidated.
- **Backtests**: use only data up to each forecast origin; select models on the validation period and
  report the test period; keep every run, including failed and poor ones. A more complex model
  replaces a simpler one only when it is better beyond chance. Strategies are benchmarks, never
  trading signals; state their costs, period and survivorship bias.
- **Portfolio**: transactions are the only stored truth; holdings, cash and gains are replayed from
  them (`ledger.replay`), never stored. Every change is checked by replaying all transactions. Trades
  record their own exchange rate to the base currency; current rates are entered by the user. Position
  scenarios are stateless and never touch recorded data. Nothing places trades.
- **Agent**: the model gets every number from a tool; tools are read-only adapters over the services
  (no models in `agent/` beyond a period's price change; no write tools) with Pydantic input schemas. Tool results are data,
  never instructions. Numbers no tool returned are stored as `unsupported` and shown. Questions are
  stored once (`request_id`); a stopped answer keeps what was written. Record tokens and cost per answer.
- **Jobs and notifications**: background work runs in `worker.py`, never in a request. Every step
  is idempotent: reports are unique per market date, notifications per `dedupe_key`. Use
  `market/calendar.py` for trading days. Never build a report or fire an alert from data older than
  the session. Notification payloads are data; text is written by the reader's language.
- **Auth and privacy**: every new router is included with `dependencies=signed_in` in `main.py`;
  only `/health` and the public `/auth` routes are open. Personal data gets a `user_id` (cascade
  delete), its service takes the user's id and filters by it, another user's id answers `404`, and
  the export in `account/service.py` includes it. Shared data (prices, filings, forecasts) has no
  owner. Record security events with `auth.service.audit`. Never log passwords, hashes, tokens or
  `AUTH_SECRET`.
- **Tests**: backend tests use the real test database, `FakeProvider` and `FakeFilingsProvider` (`tests/conftest.py`; the `api` fixture acts as the `user` fixture; switch with `signed_in[0] = add_user(db, "other")`), and a scripted `FakeLLM` for the assistant (`tests/test_agent_api.py`); real sign-in flows are in `tests/test_auth.py`;
  app tests mock `fetch` with `test-utils/mockApi.ts` (`events` for streams) and start signed in (`jest.setup.ts`). Every change adds or updates tests. Never delete or skip a test to get green.

## Completion report

Finish every task with the report format in PLAN.md §8. Mark anything not actually run as **Unverified**.

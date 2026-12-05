# Architecture

Modular monolith. One FastAPI service, one PostgreSQL database, one Expo app.

```text
iOS / Android / Web (one Expo app)
      │  HTTPS, JSON
      ▼
FastAPI  /api/v1   (finpilotapi.<domain>)
      │  SQLAlchemy
      ▼
PostgreSQL 16
```

## Modules

| Module | Responsibility |
|---|---|
| `core` | Config, database session, error contract, health |
| `auth` | Sign-in for the single configured account; signed tokens; protects every other router |
| `market` | Securities, daily prices, provider access, plan limits, watchlist |
| `fundamentals` | SEC filings index, reported financial facts, financial statement math, valuation ratios |
| `valuation` | DCF, reverse DCF, historical and peer multiples; stateless, computed on request |
| `forecast` | Return statistics, GARCH fit, Monte Carlo price distributions, walk-forward backtests and scores of past forecasts; insert-only runs |
| `strategies` | Benchmark investment strategies replayed on stored closes with trading costs; stateless |
| `portfolio` | Recorded transactions and exchange rates; holdings, cash, gains and risk replayed from them; stateless position scenarios |
| `alerts` | Alert rules (price, risk, earnings) and when they fire |
| `notifications` | The inbox, notification settings, push devices; Expo push delivery |
| `reports` | The daily job's report: prices, forecasts, filings, alerts and a model summary; delivery |
| `agent` | Research assistant: an OpenAI-compatible model calling read-only tools over the other modules; conversations, evidence check of numbers, token use and cost |

## Boundaries

- The app talks only to the API. It never reaches the database or holds server secrets.
- Every route except `/health` and `/auth/login` requires a signed-in user (`auth.require_user`).
- Configuration is read once, in `backend/app/core/config.py`, from environment variables.
- Schema changes go through Alembic migrations in `backend/migrations/versions/`.
- External data comes only through a provider interface (`market/provider.py`,
  `fundamentals/provider.py`); see `docs/data-sources.md`.
- `fundamentals` reads stored prices from `market` (never the reverse) and never calls the price provider.
- `forecast` reads stored closes from `market` (never the reverse) and never calls the price provider.
- `strategies` reads stored closes from `market` (never the reverse) and never calls the price provider.
- `portfolio` uses `market` for securities, prices and splits (never the reverse); it records
  transactions and never places trades.
- `valuation` uses `fundamentals` and `market` (never the reverse). Only the peer comparison may load
  a peer's prices and filings through their services.
- `agent` uses the other modules' services through its tools (never the reverse) and has no models
  of its own (its one calculation is a period's price change in `get_stock_history`). The model sees only tool results; it cannot write data or place trades.
  `agent/llm.py` is the only file that knows the chat completions wire format.
- `reports` runs the daily job over `market`, `fundamentals`, `forecast`, `portfolio` and `alerts`,
  and uses `agent`'s model interface for the summary. `alerts` and `reports` create notifications
  through `notifications`, which depends on no other business module.
- The worker (`app/worker.py`) is a separate process from the API: the same image and settings,
  started as the `worker` service. It needs no app to be open.
- Backend modules are added per phase under `backend/app/<module>/`; `core/` holds shared infrastructure only.

## Environments

| `ENV` | Used by | Notes |
|---|---|---|
| `development` | `docker compose up` | Code reload, `/docs` enabled |
| `test` | `docker-compose.test.yml` | Throwaway database on tmpfs |
| `production` | Phase 10 | `/docs` disabled; runtime image target, non-root |

## App

One Expo codebase builds iOS, Android and web. The web build is static files (`output: "single"`)
hosted on Cloudflare Pages; it calls the API on a separate subdomain, allowed by `CORS_ORIGINS`.


- Navigation: Expo Router. Four tabs (Home, Research, AI, Portfolio); Settings opens as a modal from the header; so do the transaction form (`transaction.tsx`) the assistant's conversation list (`conversations.tsx`), the inbox (`notifications.tsx`, from a bell in the header) and alerts (`alerts.tsx`). The daily report is a page (`report/[date].tsx`), linked from Home.
- Layout by window width, not platform: below 900 px, bottom tabs and native headers; from 900 px
  (desktop web, tablets), a left sidebar, page headers and content in a centered 720 px column.
- Server state: TanStack Query. All requests go through `services/api.ts`.
- Theme: tokens in `theme/tokens.ts`, light and dark, chosen by the system setting.
- Language: English by default, Chinese selectable in Settings, choice stored on device.

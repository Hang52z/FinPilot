# Changelog

## Unreleased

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

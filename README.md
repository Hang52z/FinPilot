# FinPilot

AI financial research app for iOS, Android and the web. Research only — it never places trades.

Status: **Phase 10 — Deployment & Personal Release** (in progress). See [PLAN.md](PLAN.md) for the roadmap.

## Requirements

- Docker with Compose v2
- Node.js 22 (app only)

## Start

```bash
make secret     # prints the AUTH_SECRET line for .env
make up
make user       # in another terminal: asks for a username and password, adds the account
```

Postgres and the API start at `http://localhost:8000` with migrations applied. Copy `.env.example`
to `.env` and paste the `AUTH_SECRET` line first: every API route except `/health` and sign-in needs
a signed-in account. Sign-up in the app stays closed until `REGISTRATION_OPEN=true`; `make user`
adds accounts either way. Set `TIINGO_API_KEY` for market data and `SEC_USER_AGENT` (app name and your
contact email, as SEC requires) for financial statements. Check it:

```bash
curl http://localhost:8000/api/v1/health
```

The app runs on your machine, not in Docker:

```bash
make web
```

Opens the web app at `http://localhost:8081`. For iOS and Android:

```bash
make mobile
```

Press `i` for the iOS simulator or `a` for Android. On a physical device, copy
`apps/mobile/.env.example` to `apps/mobile/.env` and set `EXPO_PUBLIC_API_URL` to your computer's LAN IP.

## Develop

| Task | Command |
|---|---|
| Run every CI check | `make check` |
| Backend checks only | `make check-backend` |
| App checks only | `make check-mobile` |
| New migration | `make migration m="add securities"` |
| Add an account or reset a password | `make user` |
| Back up the database to `backups/` | `make backup` |
| Prove the newest backup restores | `make restore-check` |
| Stop | `make down` |

Backend code reloads on save. API docs are at `http://localhost:8000/docs` outside production.

## Web deployment (Cloudflare Pages)

The web app is the same Expo app exported as static files. The API runs on its own subdomain.

1. Cloudflare Pages → Create → connect this repository.
2. Root directory `apps/mobile`, build command `npx expo export --platform web`, output directory `dist`.
3. Environment variables: `NODE_VERSION=22`, `EXPO_PUBLIC_API_URL=https://finpilotapi.<your-domain>`.
4. Add your web subdomain under Custom domains.
5. On the backend, set `CORS_ORIGINS=["https://<web-subdomain>.<your-domain>"]`. Both must be on
   the same site (one registrable domain): the web app's refresh cookie is `SameSite=Strict`.

Every path serves `index.html`, so links such as `/settings` open directly. Security headers come
from `apps/mobile/public/_headers`. The site works once the API is publicly reachable (Phase 10).

## Android APK

Builds run on EAS (Expo's build service), so no Android SDK is needed. Once, in `apps/mobile`:

```bash
npx eas-cli login
npx eas-cli init          # links the app to your Expo account (writes the project id to app.json)
npx eas-cli env:create --environment preview --name EXPO_PUBLIC_API_URL \
  --value https://<api-host> --visibility plaintext
```

Then `make apk`. When the build finishes, open its link on the phone, download the APK and allow
installing it. The API must be reachable over HTTPS from the phone, and the app works only while
it is running. Push notifications need Firebase credentials on EAS; until then the app's inbox
still shows every notification.

## Layout

```text
apps/mobile/   Expo app for iOS, Android and web (Expo Router, TanStack Query, i18next)
backend/       FastAPI, SQLAlchemy, Alembic
docs/          Architecture, API contract, decision records
```

Contributors and coding agents: read [AGENTS.md](AGENTS.md) first.

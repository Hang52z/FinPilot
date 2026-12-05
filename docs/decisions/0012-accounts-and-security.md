# 0012 — Accounts, sessions, isolation and backups

Date: 2026-12-06 · Status: Accepted · Supersedes the trade-offs of 0008

## Context

Phase 9 turns the single-account app into a multi-user one: accounts, secure sessions, per-user
data, limits, an audit log, backups, export and deletion. The user chose sign-up behind a switch
that stays off, and to postpone BYOK (each user's own market data key) to Phase 11.

## Decisions

- **Accounts in the database.** `users` with scrypt hashes (unchanged format). Usernames are unique
  ignoring case. Sign-up (`/auth/register`) answers `403 registration_closed` until
  `REGISTRATION_OPEN=true`, as PLAN requires until a security review; `make user` adds an account or
  sets a new password on the server either way. Migration `0009` gives the existing data to the
  account from `AUTH_USERNAME`/`AUTH_PASSWORD_HASH`, so the same password keeps working.
- **Short access tokens, rotating refresh tokens.** Access tokens are HMAC-signed (standard library,
  no JWT dependency), last 15 minutes, and name their session, which is checked on every request
  (one indexed query) so sign-out, password change and deletion take effect at once. Refresh tokens
  are random, stored as SHA-256, and replaced on every use. A replaced token used again means a copy
  exists and ends the session; within 60 seconds it is treated as two requests racing (the web's
  tabs share one cookie) and gets an access token only. Sessions end after 30 days unused.
- **Where tokens live.** Phone: the refresh token in the keychain (expo-secure-store, the one new
  dependency, required by PLAN). Web: an HttpOnly, Secure, SameSite=Strict cookie scoped to
  `/api/v1/auth`, so scripts never read it and other sites cannot send it; the web app and API are
  on one site. Access tokens stay in memory. The API client renews once on `401` and signs out when
  renewal is refused, not when the network fails.
- **Isolation by owner column.** Every personal table has `user_id` (cascade delete); services take
  the user's id and filter by it, and another user's id answers `404`. A test walks every resource
  as a second user; another test asks every route in the OpenAPI schema without a token.
  Transactions' `request_id` became unique per portfolio, so one user's id cannot return another's
  transaction. A push token belongs to the last user signed in on that phone.
- **Shared market data.** Prices, filings, forecasts and backtests stay shared and cached once.
  With sign-up closed and accounts added by the owner, this is sharing within the owner's own
  circle; see Trade-offs.
- **Limits in the process.** 300 requests a minute per user, 5 wrong passwords per username per
  15 minutes (a lockout of one name, not everyone, as 0008 had), 10 sign-ups an hour. One API
  process, so memory is enough; a restart clears the counts.
- **Audit log.** `audit_events` records sign-ins and failures, sign-outs, password changes and
  resets, refresh token reuse, exports and deletions: event, user id, session id, time. No names,
  passwords, tokens or addresses; kept after an account is deleted, when the id no longer leads to a
  person. A test checks that passwords and tokens never reach the logs.
- **Export and deletion.** `GET /account/export` returns everything the account owns as JSON
  (without password hashes or push tokens). `DELETE /account` needs the password and deletes the
  user; the database cascades to every owned row.
- **Backups.** `make backup` writes a `pg_dump` custom-format file to `backups/` (ignored by Git);
  `make restore-check` restores the newest into a scratch database next to the live one and compares
  the schema version and every table's row count. It was run before migration `0009` on real data.
- **Secrets.** Only in `.env` (ignored by Git) and the environment. Production refuses to start with
  an `AUTH_SECRET` under 32 characters; `make secret` prints one.

## Trade-offs

- **BYOK is postponed (Phase 11).** Personal data plans are usually for the subscriber's own use;
  check the provider's terms before adding anyone. Until each user brings a key and cached data is
  separated by it, add only people the plan allows, and keep sign-up closed.
- **Encryption at rest is the disk's.** Passwords are scrypt hashes and refresh tokens SHA-256;
  other data is stored in clear in PostgreSQL and in backups. Use full-disk encryption (BitLocker)
  on the machine that holds the database and the `backups/` folder. Field encryption comes with
  BYOK, the first stored secret that needs it.
- **No list of signed-in devices.** Changing the password signs every other device out; a device
  list can come when there is a need.
- **Lockout per username** lets someone keep one named account out for 15 minutes; addresses
  cannot be trusted behind the tunnel (0008), so they are not used.
- Downgrading `0009` works only while one user has data.
- Every device signs in once after this upgrade: old tokens are a different format.

## Effects

- UX: sign-in as before (sign-up appears only when open); Settings → Password and data: change
  password, export, delete account. Sessions renew silently.
- DX: `make user`, `make secret`, `make backup`, `make restore-check`; `api` test fixture acts as a
  real user and can switch users (`signed_in[0] = other`).
- AX: stable codes (`rate_limited`, `registration_closed`, `username_taken`, `invalid_username`,
  `invalid_password`); the session flow is documented in `docs/api.md`.

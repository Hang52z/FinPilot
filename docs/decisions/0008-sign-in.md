# 0008 — Sign-in for a single account

Date: 2026-12-03 · Status: Accepted

## Why now

The API had no authentication. Reached over the internet (a Cloudflare Tunnel to a home machine),
anyone could spend the Tiingo quota, start backtests and change the watchlist. Cloudflare Access in
front helps, but the API should not depend on it. The user asked for a simple sign-in now, separate
from Phase 9.

## What

- **One account**, configured on the server: `AUTH_USERNAME`, `AUTH_PASSWORD_HASH`, `AUTH_SECRET`.
  `make password` reads the password without echo and prints the three lines. No users table and
  no registration: PLAN forbids public registration before Phase 9's security review.
- **Every route but `/health` and `/auth/login`** requires `Authorization: Bearer <token>`. Without
  an account configured they answer `503 auth_not_configured`; there is no open mode.
- **Passwords**: scrypt (N=2^15, r=8, p=1) with a random salt, from the standard library; compared
  in constant time. The stored format uses `:` separators because Docker Compose reads `$` in `.env`
  as a variable.
- **Tokens**: HMAC-SHA256-signed `{sub, exp}`, 30 days, standard library only. Not stored: signing
  out deletes the token on the device; changing `AUTH_SECRET` signs every device out.
- **Brute force**: 5 wrong passwords within 15 minutes lock sign-in for everyone until the oldest
  failure ages out. Per-account, not per-IP: behind the tunnel every request comes from the same
  connector, and client IP headers can be forged without it. The count lives in the API process.
- **App**: a sign-in screen guards every route (`Stack.Protected`). The session (username and token)
  is kept in memory and in AsyncStorage across launches; a `401 unauthorized` signs out and clears
  cached responses. Settings shows the account and Sign out.

## Trade-offs (kept simple on purpose, revisit in Phase 9)

- No server-side sessions or refresh tokens, so a single stolen token cannot be revoked alone; the
  remedy is rotating `AUTH_SECRET`. The user chose this over server-side sessions.
- AsyncStorage is localStorage on the web and unencrypted on devices. Phase 9 moves native tokens to
  the platform keychain (expo-secure-store) and the web to an HttpOnly cookie.
- The lockout can be triggered by someone else to keep the owner out for 15 minutes; acceptable for
  one personal account behind Cloudflare Access.
- One account means data is not per user (the watchlist is shared). Phase 9 adds users and isolation.

## Effects

- UX: one sign-in screen, then the app as before; Sign out in Settings.
- DX: `make password`; API tests bypass sign-in through a dependency override, `test_auth.py`
  covers it end to end.
- AX: stable error codes (`unauthorized`, `invalid_credentials`, `too_many_attempts`,
  `auth_not_configured`); `docs/api.md` documents the flow.

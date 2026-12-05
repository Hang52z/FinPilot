# 0011 — Daily reports, alerts and notifications

Date: 2026-12-05 · Status: Accepted

## Context

Phase 8 brings market information to the user without opening the app: a daily report, price,
risk and earnings alerts, and push notifications. The user reads FinPilot in a browser and has no
phone build yet, and Expo push reaches only installed apps. The user chose to build reports and
alerts with an in-app inbox now, with push delivery written and tested for when the phone app exists.

## Decisions

- **A worker process, not a scheduler library.** `app/worker.py` loops every minute and runs
  idempotent steps; the `worker` service in Docker Compose runs it with the API's image and settings.
  No Celery, Redis or cron (PLAN 3.1: only when needed). Every step can run any number of times.
- **One pipeline per NYSE session.** The session comes from `market/calendar.py`, the exchange's
  holiday rules (weekend observance, Good Friday from Easter, Juneteenth from 2022). Unscheduled
  closures are not known in advance; on one, prices do not update and the report fails rather than
  repeating the previous day. Sync, forecast, model scoring and alerts run in that order inside the
  report job, so later steps run only when the prices are current.
- **No report from old data.** A stock whose close is not the session's is marked stale and never
  fires an alert; with no current stock the report fails (`data_not_updated`), is retried every
  30 minutes up to 6 times, and is never delivered.
- **Exactly once.** Reports are unique per market date; notifications have a unique key (per report
  date, or per alert and market date). A rerun, a restart or two workers cannot send twice.
- **Alerts are rules with state.** Price levels fire on a crossing of the close; risk measures fire
  when rising to the threshold and must fall back below it first; earnings alerts fire for filings
  after the last one seen. A cooldown applies on top. The risk values (21-day volatility, drawdown,
  probability of a 10% fall) come from the same 30-day forecast the report shows.
- **Earnings dates are not predicted.** SEC data has filings, not announced dates, so earnings alerts
  fire when the 10-K, 10-Q or earnings 8-K arrives, with the latest quarter's growth. A date reminder
  needs an earnings calendar source.
- **Notifications are data.** The payload holds values; the app writes the text in the reader's
  language, and push messages are written on the server in the settings' language (kept in sync with
  the app language). Each category can be switched off.
- **Push is ready but has no device yet.** `notifications/push.py` sends through Expo's push API
  and forgets devices Expo reports as gone; `POST /notifications/devices` registers a token. The app
  does not register one yet: that needs `expo-notifications`, a development build and an Expo
  project, which come with the phone app. Until then notifications are stored with `no_device`.
- **Delivery at the user's time.** Default Australia/Melbourne 10:30, changeable; time zones come
  from the IANA database, so daylight saving is handled. A report finished after that time is
  delivered at once (on that day) instead of the next day.
- **The summary is optional.** It is written by the configured model from the report data, checked
  with the assistant's evidence check, and the report is complete without it.

## Trade-offs

- The weekly portfolio review (PLAN's default schedule) is not a separate job: every daily report
  has the portfolio section. A weekly review can be added when its content is decided.
- The summary's tokens are stored on the report, not counted in the assistant's monthly budget,
  which would make `agent` depend on `reports`.
- The worker runs only while the computer runs, like the API and the local model.
- A notification about an alert stays in the inbox even if the alert is deleted later.

## Effects

- UX: a daily report on Home and its own page; a bell opens the inbox; alerts are set in one place;
  notification time and categories in Settings.
- DX: `alerts`, `reports`, `notifications` modules, a tested calendar and rule set, and a worker
  whose job is tested end to end with fake providers; migration `0008`.
- AX: stable error codes; payloads and routes documented in `docs/api.md`.

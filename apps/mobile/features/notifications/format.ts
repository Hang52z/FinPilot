import type { TFunction } from 'i18next';

import { formatMarketDate, formatPrice } from '@/features/market/format';
import type { TranslationKey } from '@/i18n';
import type { AlertKind, Payload } from '@/services/notifications';

const PRICE_KINDS: readonly AlertKind[] = ['price_above', 'price_below'];

/** Prices for the price levels, percents for everything else. */
export function formatThreshold(kind: AlertKind, value: string, locale: string): string {
  return PRICE_KINDS.includes(kind) ? formatPrice(value, 'USD', locale) : `${Number(value)}%`;
}

/** A notification's title and body in the reader's language, from its data. */
export function notificationText(
  payload: Payload,
  t: TFunction,
  locale: string,
): { title: string; body: string } {
  const date = (d: string) => formatMarketDate(d, locale);
  switch (payload.type) {
    case 'report':
      return {
        title: t('notifications.report.title', { date: date(payload.date) }),
        body: t('notifications.report.body', { count: payload.count }),
      };
    case 'earnings': {
      const growth =
        payload.revenue_growth !== null || payload.earnings_growth !== null
          ? ` · ${t('notifications.earnings.growth', {
              revenue: payload.revenue_growth === null ? '—' : `${payload.revenue_growth}%`,
              earnings: payload.earnings_growth === null ? '—' : `${payload.earnings_growth}%`,
            })}`
          : '';
      return {
        title: t('notifications.earnings.title', { symbol: payload.symbol, form: payload.form }),
        body: t('notifications.earnings.body', { filed: date(payload.filed) }) + growth,
      };
    }
    case 'alert': {
      const k = payload.alert;
      const values = {
        symbol: payload.symbol ?? '',
        value: payload.value === null ? '—' : formatThreshold(k, payload.value, locale),
        threshold: payload.threshold === null ? '—' : formatThreshold(k, payload.threshold, locale),
        date: date(payload.date),
      };
      return {
        title: t(`notifications.alert.${k}.title` as TranslationKey, values),
        body: t(`notifications.alert.${k}.body` as TranslationKey, values),
      };
    }
  }
}

export type AlertDraft = { kind: AlertKind; symbol: string; threshold: string };
export type AlertErrors = Partial<Record<'symbol' | 'threshold', TranslationKey>>;

/** The API's limits: a price above 0, or a percent above 0 (at most 100; 1000 for volatility). */
export function validateAlert(draft: AlertDraft): {
  body?: { kind: AlertKind; symbol?: string; threshold?: string };
  errors: AlertErrors;
} {
  const errors: AlertErrors = {};
  const symbol = draft.symbol.trim().toUpperCase();
  const needsSymbol = draft.kind !== 'concentration';
  const needsThreshold = draft.kind !== 'earnings';
  if (needsSymbol && !/^[A-Z0-9.-]{1,10}$/.test(symbol)) errors.symbol = 'alerts.errors.symbol';
  const text = draft.threshold.trim();
  const value = Number(text);
  if (needsThreshold) {
    const max = PRICE_KINDS.includes(draft.kind) ? 1e9 : draft.kind === 'volatility' ? 1000 : 100;
    if (!/^\d+(\.\d{1,4})?$/.test(text) || !(value > 0)) errors.threshold = 'alerts.errors.number';
    else if (value > max) errors.threshold = 'alerts.errors.percent';
  }
  if (Object.keys(errors).length) return { errors };
  return {
    errors,
    body: {
      kind: draft.kind,
      ...(needsSymbol ? { symbol } : {}),
      ...(needsThreshold ? { threshold: text } : {}),
    },
  };
}

import { formatThreshold, notificationText, validateAlert } from '@/features/notifications/format';
import type { Payload } from '@/services/notifications';
import i18n from '@/i18n';

beforeAll(async () => {
  await i18n.changeLanguage('en');
});

const t = i18n.t.bind(i18n);

it('writes notifications from their data', () => {
  expect(notificationText({ type: 'report', date: '2026-11-25', count: 3 }, t, 'en')).toEqual({
    title: 'Daily report · Nov 25, 2026',
    body: 'Closes, forecasts and filings for 3 stocks',
  });
  const downside = {
    type: 'alert',
    alert: 'downside',
    alert_id: 1,
    symbol: 'NVDA',
    value: '21.40',
    threshold: '20',
    date: '2026-11-25',
  } as const;
  expect(notificationText(downside, t, 'en').title).toBe('NVDA: 21.4% chance of a 10% fall');
  const earnings: Payload = {
    type: 'earnings',
    alert: 'earnings',
    alert_id: 2,
    symbol: 'NVDA',
    date: '2026-11-25',
    form: '10-Q',
    filed: '2026-11-19',
    items: [],
    filing_url: 'https://sec.gov',
    revenue_growth: '62.5',
    earnings_growth: null,
  };
  expect(notificationText(earnings, t, 'en')).toEqual({
    title: 'NVDA filed a 10-Q',
    body: 'Filed with the SEC on Nov 19, 2026 · revenue 62.5%, earnings — year on year',
  });
});

it('checks alerts as the API does', () => {
  const draft = { kind: 'price_above', symbol: ' nvda ', threshold: '150.5' } as const;
  expect(validateAlert(draft).body).toEqual({
    kind: 'price_above',
    symbol: 'NVDA',
    threshold: '150.5',
  });
  expect(validateAlert({ ...draft, symbol: '' }).errors).toEqual({
    symbol: 'alerts.errors.symbol',
  });
  expect(validateAlert({ ...draft, threshold: '0' }).errors).toEqual({
    threshold: 'alerts.errors.number',
  });
  expect(validateAlert({ ...draft, kind: 'drawdown', threshold: '101' }).errors).toEqual({
    threshold: 'alerts.errors.percent',
  });
  expect(validateAlert({ ...draft, kind: 'volatility', threshold: '150' }).errors).toEqual({});
  expect(validateAlert({ kind: 'concentration', symbol: '', threshold: '30' }).body).toEqual({
    kind: 'concentration',
    threshold: '30',
  });
  expect(validateAlert({ kind: 'earnings', symbol: 'NVDA', threshold: '' }).body).toEqual({
    kind: 'earnings',
    symbol: 'NVDA',
  });
  expect(formatThreshold('price_below', '120', 'en')).toBe('$120.00');
  expect(formatThreshold('change_pct', '5.50', 'en')).toBe('5.5%');
});

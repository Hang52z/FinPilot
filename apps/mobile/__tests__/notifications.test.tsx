import { act, fireEvent } from '@testing-library/react-native';
import { renderRouter, screen } from 'expo-router/testing-library';

import i18n from '@/i18n';
import { healthy, mockApi, nvda } from '@/test-utils/mockApi';

const settle = () => act(() => jest.advanceTimersByTimeAsync(400));

beforeEach(async () => {
  await i18n.changeLanguage('en');
});

const priceAlert = {
  id: 2,
  category: 'price',
  payload: {
    type: 'alert',
    alert: 'price_above',
    alert_id: 1,
    symbol: 'NVDA',
    value: '151.2',
    threshold: '150',
    date: '2026-11-25',
  },
  url: '/stock/NVDA',
  created_at: '2026-11-26T01:05:00Z',
  read: false,
};

const reportNote = {
  id: 1,
  category: 'report',
  payload: { type: 'report', date: '2026-11-25', count: 2 },
  url: '/report/2026-11-25',
  created_at: '2026-11-26T01:00:00Z',
  read: true,
};

const settings = {
  timezone: 'Australia/Melbourne',
  daily_time: '10:30:00',
  language: 'en',
  report: true,
  price: true,
  risk: true,
  earnings: true,
};

const report = {
  market_date: '2026-11-25',
  status: 'complete',
  error: null,
  stocks: 2,
  finished_at: '2026-11-26T01:00:00Z',
  data: {
    market_date: '2026-11-25',
    stocks: [
      {
        symbol: 'NVDA',
        name: 'NVIDIA Corp',
        currency: 'USD',
        close: '149.3000',
        date: '2026-11-25',
        change_pct: '-3.91',
        fresh: true,
        forecast: {
          horizon: 30,
          model: 'garch',
          p5: '120.1000',
          p50: '150.0000',
          p95: '190.4000',
          probability_of_loss: '47.66',
          downside_probability: '17.92',
          validated: false,
        },
        filings: [{ form: '8-K', filed: '2026-11-23', items: ['5.02'], url: 'https://sec.gov' }],
      },
      {
        symbol: 'AAPL',
        name: 'Apple Inc',
        currency: 'USD',
        close: '230.0000',
        date: '2026-11-24',
        change_pct: null,
        fresh: false,
      },
    ],
    portfolio: null,
    alerts: [2],
  },
  summary: '- **NVDA** fell 3.91% to $149.30.\n- AAPL was not updated.',
  summary_error: null,
  summary_unsupported: [],
  model: 'gemma4:12b',
  input_tokens: 800,
  output_tokens: 60,
};

const routes = {
  'GET /health': healthy,
  'GET /watchlist': { items: [], source: 'tiingo', fetched_at: null },
  'GET /notifications': { notifications: [priceAlert, reportNote], unread: 1 },
  'POST /notifications/read': () => ({ status: 204 }),
  'GET /notifications/settings': settings,
  'GET /reports/latest': report,
  'GET /reports/2026-11-25': report,
  'GET /market/stocks/NVDA': {
    ...nvda,
    exchange: 'NASDAQ',
    description: null,
    stats: null,
    currency: 'USD',
    source: 'tiingo',
    fetched_at: null,
  },
};

it('reads the inbox and opens what a notification is about', async () => {
  const calls = mockApi(routes);
  await renderRouter('./app', { initialUrl: '/' });

  await fireEvent.press(await screen.findByLabelText('Notifications, 1 unread'));
  expect(await screen.findByText('NVDA closed above $150.00')).toBeOnTheScreen();
  expect(screen.getByText(/^Close \$151\.20 on Nov 25, 2026 · /)).toBeOnTheScreen();
  expect(screen.getAllByText('Daily report · Nov 25, 2026').length).toBeGreaterThan(0);
  await settle();
  expect(calls).toContain('POST /notifications/read');

  await fireEvent.press(screen.getByText('NVDA closed above $150.00'));
  await settle();
  expect(calls).toContain('GET /market/stocks/NVDA');
});

it('shows the daily report on Home and in full', async () => {
  mockApi(routes);
  await renderRouter('./app', { initialUrl: '/' });

  await fireEvent.press(await screen.findByText('Daily report · Nov 25, 2026'));
  expect(await screen.findByText('Summary by gemma4:12b, from the data below')).toBeOnTheScreen();
  expect(
    screen.getByText('30 days: $120.10 – $190.40 · 17.92% chance of a 10% fall · Unvalidated'),
  ).toBeOnTheScreen();
  expect(screen.getByText('New filings: 8-K Nov 23, 2026')).toBeOnTheScreen();
  expect(screen.getByText('Not updated · Nov 24, 2026')).toBeOnTheScreen();
  expect(
    screen.getByText('Daily closes of Nov 25, 2026 · Tiingo · not real-time'),
  ).toBeOnTheScreen();
});

it('adds, switches off and deletes alerts', async () => {
  const posted: unknown[] = [];
  let alerts: object[] = [];
  const calls = mockApi({
    ...routes,
    'GET /alerts': () => ({ body: { alerts } }),
    'POST /alerts': ({ body }) => {
      posted.push(body);
      alerts = [
        {
          id: 5,
          kind: 'price_below',
          symbol: 'NVDA',
          threshold: '120',
          cooldown_days: 1,
          enabled: true,
          last_fired_on: null,
          created_at: '2026-11-26T01:00:00Z',
        },
      ];
      return { status: 201, body: alerts[0] };
    },
    'PATCH /alerts/5': () => ({ body: alerts[0] }),
    'DELETE /alerts/5': () => {
      alerts = [];
      return { status: 204 };
    },
  });
  await renderRouter('./app', { initialUrl: '/alerts' });
  expect(await screen.findByText('No alerts')).toBeOnTheScreen();

  await fireEvent.press(screen.getByRole('tab', { name: 'Closes below' }));
  await fireEvent.press(screen.getByRole('button', { name: 'Add alert' }));
  expect(screen.getByText('Enter a symbol')).toBeOnTheScreen();
  expect(screen.getByText('Enter a number above 0')).toBeOnTheScreen();

  await fireEvent.changeText(screen.getByLabelText('Symbol'), 'nvda');
  await fireEvent.changeText(screen.getByLabelText('Price (USD)'), '120');
  await fireEvent.press(screen.getByRole('button', { name: 'Add alert' }));
  await settle();
  expect(posted).toEqual([{ kind: 'price_below', symbol: 'NVDA', threshold: '120' }]);
  expect(await screen.findByText('NVDA · Closes below · $120.00')).toBeOnTheScreen();

  await fireEvent(screen.getByLabelText('NVDA · Closes below · $120.00 on'), 'valueChange', false);
  await settle();
  expect(calls).toContain('PATCH /alerts/5');

  await fireEvent.press(screen.getByRole('button', { name: 'Delete' }));
  expect(calls).not.toContain('DELETE /alerts/5');
  await fireEvent.press(screen.getByRole('button', { name: 'Confirm delete' }));
  await settle();
  expect(calls).toContain('DELETE /alerts/5');
});

it('changes notification settings, including the report language', async () => {
  const saved: Record<string, unknown>[] = [];
  mockApi({
    ...routes,
    'PUT /notifications/settings': ({ body }) => {
      saved.push(body as Record<string, unknown>);
      return { body };
    },
  });
  await renderRouter('./app', { initialUrl: '/settings' });

  await fireEvent(await screen.findByLabelText('Risk alerts'), 'valueChange', false);
  await settle();
  expect(saved.at(-1)).toMatchObject({ risk: false });

  await fireEvent.changeText(screen.getByLabelText('Daily report time'), '7:5');
  await fireEvent(screen.getByLabelText('Daily report time'), 'endEditing');
  expect(screen.getByText('Enter a time as HH:MM')).toBeOnTheScreen();
  await fireEvent.changeText(screen.getByLabelText('Daily report time'), '07:45');
  await fireEvent(screen.getByLabelText('Daily report time'), 'endEditing');
  await settle();
  expect(saved.at(-1)).toMatchObject({ daily_time: '07:45' });

  await fireEvent.press(screen.getByRole('radio', { name: '中文' }));
  await settle();
  expect(saved.at(-1)).toMatchObject({ language: 'zh' });
});

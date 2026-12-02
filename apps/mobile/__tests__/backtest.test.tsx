import { act, fireEvent } from '@testing-library/react-native';
import { renderRouter, screen } from 'expo-router/testing-library';

import i18n from '@/i18n';
import { healthy, mockApi, nvda, nvdaBacktest, nvdaForecast } from '@/test-utils/mockApi';

const market = {
  'GET /health': healthy,
  'GET /watchlist': { items: [], source: 'tiingo', fetched_at: null },
  'GET /market/stocks/NVDA': {
    ...nvda,
    exchange: 'NASDAQ',
    description: null,
    stats: null,
    currency: 'USD',
    source: 'tiingo',
    fetched_at: '2026-11-25T23:32:49Z',
  },
  'GET /market/stocks/NVDA/history': {
    symbol: 'NVDA',
    range: '1Y',
    source: 'tiingo',
    as_of: null,
    fetched_at: null,
    bars: [],
  },
  // Other sections are covered in their own tests.
  'GET /fundamentals/NVDA': () => ({ status: 404, body: { error: 'company_not_found' } }),
  'GET /fundamentals/NVDA/filings': () => ({ status: 404, body: { error: 'company_not_found' } }),
  'GET /valuation/NVDA': () => ({ status: 404, body: { error: 'company_not_found' } }),
  'GET /strategies/NVDA': () => ({ status: 422, body: { error: 'insufficient_history' } }),
  'GET /forecast/NVDA': nvdaForecast,
};

/** Lets responses arrive and render. renderRouter uses fake timers. */
const settle = (ms = 100) => act(() => jest.advanceTimersByTimeAsync(ms));

beforeEach(async () => {
  await i18n.changeLanguage('en');
});

async function open() {
  await renderRouter('./app', { initialUrl: '/stock/NVDA' });
  await screen.findByRole('header', { name: 'Backtest' });
  await settle();
}

it('shows how each model forecast at this horizon in the test period', async () => {
  mockApi({ ...market, 'GET /forecast/NVDA/backtest': nvdaBacktest });
  await open();

  expect(screen.getByText('In 90% range')).toBeOnTheScreen();
  expect(screen.getByText('6.70')).toBeOnTheScreen(); // GBM CRPS
  expect(screen.getByText('81.67%')).toBeOnTheScreen(); // GARCH coverage
  expect(screen.getByText(/Validated at 30 days: Random walk, GBM, Bootstrap/)).toBeOnTheScreen();
  expect(screen.getByText(/Selected on the validation period: GBM/)).toBeOnTheScreen();
  expect(
    screen.getByText(
      'Test Nov 24, 2021 – Nov 13, 2026 · validation from Nov 28, 2016 · 120 origins every 21 trading days · 2,000 paths · seed 1234567890123 · closes to Nov 25, 2026',
    ),
  ).toBeOnTheScreen();
  expect(screen.queryByRole('button', { name: 'Run' })).toBeNull(); // already current

  await fireEvent.press(screen.getByRole('tab', { name: '90D' }));
  await settle();

  expect(screen.getByText(/No model validated at 90 days/)).toBeOnTheScreen();
});

it('runs a backtest and polls until it completes', async () => {
  let state: 'none' | 'running' | 'complete' = 'none';
  const calls = mockApi({
    ...market,
    'GET /forecast/NVDA/backtest': () => ({
      body:
        state === 'complete'
          ? nvdaBacktest
          : { ...nvdaBacktest, status: state, run: null, current: false },
    }),
    'POST /forecast/NVDA/backtest': () => {
      state = 'running';
      return { status: 202, body: { ...nvdaBacktest, status: 'running', run: null } };
    },
  });
  await open();

  await fireEvent.press(screen.getByRole('button', { name: 'Run' }));
  await settle();

  expect(calls).toContain('POST /forecast/NVDA/backtest');
  expect(screen.getByLabelText('Backtesting')).toBeOnTheScreen();

  state = 'complete';
  const forecasts = calls.filter((c) => c.startsWith('GET /forecast/NVDA?')).length;
  await settle(3000);
  await settle();

  expect(screen.getByText(/Validated at 30 days/)).toBeOnTheScreen();
  // `validated` may have changed: the forecast is asked again.
  expect(calls.filter((c) => c.startsWith('GET /forecast/NVDA?')).length).toBeGreaterThan(
    forecasts,
  );
});

it('offers to update a backtest made on older closes', async () => {
  mockApi({ ...market, 'GET /forecast/NVDA/backtest': { ...nvdaBacktest, current: false } });
  await open();

  expect(screen.getByRole('button', { name: 'Update' })).toBeOnTheScreen();
  expect(screen.getByText('6.70')).toBeOnTheScreen(); // the older results stay visible
});

it('reports a failed backtest and retries it', async () => {
  const calls = mockApi({
    ...market,
    'GET /forecast/NVDA/backtest': { ...nvdaBacktest, status: 'failed', run: null, current: false },
    'POST /forecast/NVDA/backtest': () => ({
      status: 202,
      body: { ...nvdaBacktest, status: 'running', run: null },
    }),
  });
  await open();

  expect(screen.getByText('The backtest failed')).toBeOnTheScreen();
  await fireEvent.press(screen.getByRole('button', { name: 'Retry' }));
  await settle();

  expect(calls).toContain('POST /forecast/NVDA/backtest');
});

it('shows how published forecasts turned out', async () => {
  mockApi({
    ...market,
    'GET /forecast/NVDA/backtest': {
      ...nvdaBacktest,
      live: [
        {
          model: 'garch',
          horizon: 30,
          metrics: {
            ...nvdaBacktest.run.horizons[1].models[3].test,
            count: 4,
            coverage_90: '75.00',
          },
        },
      ],
    },
  });
  await open();

  expect(
    screen.getByText('Since publishing: 4 forecasts matured, 75.00% inside the 90% range'),
  ).toBeOnTheScreen();
});

it('says when the forecast model passed its backtest', async () => {
  mockApi({
    ...market,
    'GET /forecast/NVDA': { ...nvdaForecast, validated: true },
    'GET /forecast/NVDA/backtest': nvdaBacktest,
  });
  await open();

  expect(
    screen.getByText(/Backtested: calibrated and no worse than a random walk at this horizon\./),
  ).toBeOnTheScreen();
  expect(screen.queryByText(/Not yet validated/)).toBeNull();
});

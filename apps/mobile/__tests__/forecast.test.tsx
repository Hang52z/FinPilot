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
  // Financials and valuation are covered in their own tests.
  'GET /fundamentals/NVDA': () => ({ status: 404, body: { error: 'company_not_found' } }),
  'GET /fundamentals/NVDA/filings': () => ({ status: 404, body: { error: 'company_not_found' } }),
  'GET /valuation/NVDA': () => ({ status: 404, body: { error: 'company_not_found' } }),
  'GET /strategies/NVDA': () => ({ status: 422, body: { error: 'insufficient_history' } }),
  'GET /forecast/NVDA/backtest': { ...nvdaBacktest, status: 'none', run: null, current: false },
};

/** Lets responses arrive and render. renderRouter uses fake timers. */
const settle = () => act(() => jest.advanceTimersByTimeAsync(100));

beforeEach(async () => {
  await i18n.changeLanguage('en');
});

async function open() {
  await renderRouter('./app', { initialUrl: '/stock/NVDA' });
  return screen.findByRole('header', { name: 'Forecast' });
}

it('shows the simulated price range and risk measures', async () => {
  mockApi({ ...market, 'GET /forecast/NVDA': nvdaForecast });
  await open();

  expect(screen.getByText('$120.10 – $190.40')).toBeOnTheScreen();
  expect(screen.getByText('$153.90')).toBeOnTheScreen();
  expect(screen.getByText('▲ +1.12%')).toBeOnTheScreen();
  expect(screen.getByText('47.66%')).toBeOnTheScreen(); // probability of loss
  expect(screen.getByText('21.27%')).toBeOnTheScreen(); // VaR
  expect(screen.getByText('27.85%')).toBeOnTheScreen(); // CVaR
});

it('charts the bands day by day', async () => {
  mockApi({ ...market, 'GET /forecast/NVDA': nvdaForecast });
  await open();

  const chart = screen.getByRole('adjustable', { name: '7-trading-day price forecast' });
  expect(chart).toHaveAccessibilityValue({
    text: 'Day 7 · $120.10 – $190.40 · median $153.90',
  });

  await fireEvent(chart, 'accessibilityAction', { nativeEvent: { actionName: 'decrement' } });

  expect(chart).toHaveAccessibilityValue({
    text: 'Day 6 · $123.30 – $186.40 · median $153.70',
  });
});

it('names the run, its data cut-off and that it is not validated', async () => {
  mockApi({ ...market, 'GET /forecast/NVDA': nvdaForecast });
  await open();

  expect(
    screen.getByText(
      /GARCH · 10,000 paths · seed 4823019348120934 · closes Nov 30, 2021 – Nov 30, 2026 · generated .* · Tiingo/,
    ),
  ).toBeOnTheScreen();
  expect(
    screen.getByText(/Not yet validated by backtesting; not a trading signal\./),
  ).toBeOnTheScreen();
});

it('switches model and horizon', async () => {
  const calls = mockApi({ ...market, 'GET /forecast/NVDA': nvdaForecast });
  await open();
  expect(calls).toContain('GET /forecast/NVDA?model=garch&horizon=30');

  await fireEvent.press(screen.getByRole('tab', { name: 'GBM' }));
  await fireEvent.press(screen.getByRole('tab', { name: '90D' }));
  await settle();

  expect(calls).toContain('GET /forecast/NVDA?model=gbm&horizon=30');
  expect(calls).toContain('GET /forecast/NVDA?model=gbm&horizon=90');
});

it('separates ending beyond a target from reaching it', async () => {
  const calls = mockApi({
    ...market,
    'GET /forecast/NVDA': () => ({
      body: calls[calls.length - 1].includes('target=')
        ? {
            ...nvdaForecast,
            target: { price: '180', end_probability: '9.12', touch_probability: '15.40' },
          }
        : nvdaForecast,
    }),
  });
  await open();

  await fireEvent.changeText(screen.getByLabelText('Target price'), '$180');
  await fireEvent(screen.getByLabelText('Target price'), 'submitEditing');
  await settle();

  expect(calls).toContain('GET /forecast/NVDA?model=garch&horizon=30&target=180');
  expect(screen.getByText('Ends at or above $180.00')).toBeOnTheScreen();
  expect(screen.getByText('9.12%')).toBeOnTheScreen();
  expect(screen.getByText('Reaches $180.00 within 7 days')).toBeOnTheScreen();
  expect(screen.getByText('15.40%')).toBeOnTheScreen();
});

it('rejects a target that is not a price', async () => {
  const calls = mockApi({ ...market, 'GET /forecast/NVDA': nvdaForecast });
  await open();
  const requests = calls.length;

  await fireEvent.changeText(screen.getByLabelText('Target price'), '-5');
  await fireEvent(screen.getByLabelText('Target price'), 'submitEditing');
  await settle();

  expect(screen.getByText('Enter a positive price')).toBeOnTheScreen();
  expect(calls.length).toBe(requests);
});

it('shows fitted parameters and return statistics on request', async () => {
  mockApi({ ...market, 'GET /forecast/NVDA': nvdaForecast });
  await open();
  expect(screen.queryByText('ν (tail degrees of freedom)')).toBeNull();

  await fireEvent.press(screen.getByRole('button', { name: 'Model details' }));

  expect(screen.getByText('ν (tail degrees of freedom)')).toBeOnTheScreen();
  expect(screen.getByText('5.847')).toBeOnTheScreen();
  expect(screen.getByText('Excess kurtosis')).toBeOnTheScreen();
  expect(screen.getByText('6.61')).toBeOnTheScreen();
});

it('says when the requested model fell back to a simpler one', async () => {
  mockApi({
    ...market,
    'GET /forecast/NVDA': { ...nvdaForecast, used_model: 'gbm', fallback: 'garch_fit_failed' },
  });
  await open();

  expect(
    screen.getByText('GARCH could not be fitted to this history; showing GBM.'),
  ).toBeOnTheScreen();
});

it('explains when there is too little history', async () => {
  mockApi({
    ...market,
    'GET /forecast/NVDA': () => ({ status: 422, body: { error: 'insufficient_history' } }),
  });
  await open();

  expect(
    screen.getByText('Not enough price history for a forecast (about a year is needed)'),
  ).toBeOnTheScreen();
  expect(screen.queryByRole('button', { name: 'Retry' })).toBeNull();
});

import { fireEvent, userEvent } from '@testing-library/react-native';
import { renderRouter, screen, waitFor } from 'expo-router/testing-library';

import i18n from '@/i18n';
import { healthy, mockApi, nvda } from '@/test-utils/mockApi';

const stock = {
  ...nvda,
  exchange: 'NASDAQ',
  description: 'NVIDIA is the world leader in accelerated computing.',
  stats: {
    open: '144.0600',
    high: '150.3700',
    low: '141.1700',
    volume: 357590235,
    previous_close: '155.3800',
    year_high: '212.1900',
    year_low: '86.6200',
    average_volume: 201234567,
  },
  currency: 'USD',
  source: 'tiingo',
  fetched_at: '2026-11-25T23:32:49Z',
};
const history = {
  symbol: 'NVDA',
  range: '1Y',
  source: 'tiingo',
  as_of: '2026-11-25',
  fetched_at: '2026-11-25T23:32:49Z',
  bars: [
    {
      date: '2026-11-24',
      open: '1',
      high: '1',
      low: '1',
      close: '155.38',
      adj_close: '155.38',
      volume: 1,
    },
    {
      date: '2026-11-25',
      open: '1',
      high: '1',
      low: '1',
      close: '149.30',
      adj_close: '149.30',
      volume: 1,
    },
  ],
};

beforeEach(async () => {
  await i18n.changeLanguage('en');
});

it('shows watchlist rows with price, signed change and data source', async () => {
  mockApi({
    'GET /health': healthy,
    'GET /watchlist': { items: [nvda], source: 'tiingo', fetched_at: null },
  });
  await renderRouter('./app');

  expect(await screen.findByText('NVDA')).toBeOnTheScreen();
  expect(screen.getByText('$149.30')).toBeOnTheScreen();
  expect(screen.getByText('▼ −3.91%')).toBeOnTheScreen();
  expect(screen.getByText('Daily close · Nov 25, 2026 · Tiingo')).toBeOnTheScreen();
});

it('offers search when the watchlist is empty', async () => {
  mockApi({
    'GET /health': healthy,
    'GET /watchlist': { items: [], source: 'tiingo', fetched_at: null },
  });
  await renderRouter('./app');

  await userEvent.setup().press(await screen.findByRole('button', { name: 'Search' }));

  expect(await screen.findByLabelText('Search')).toBeOnTheScreen();
});

it('reports an unreachable server once, not twice', async () => {
  mockApi({});
  await renderRouter('./app');

  expect(await screen.findByText("Can't reach server", {}, { timeout: 5000 })).toBeOnTheScreen();
  await waitFor(() => expect(screen.getAllByText("Can't reach server")).toHaveLength(1));
});

it('shows a translated error when market data is unavailable', async () => {
  mockApi({
    'GET /health': healthy,
    'GET /watchlist': () => ({ status: 503, body: { error: 'provider_quota_exceeded' } }),
  });
  await renderRouter('./app');

  // The app retries once before showing the error.
  expect(
    await screen.findByText('Data limit reached. Try again later.', {}, { timeout: 5000 }),
  ).toBeOnTheScreen();
});

it('searches after typing and opens the result', async () => {
  const calls = mockApi({
    'GET /health': healthy,
    'GET /watchlist': { items: [], source: 'tiingo', fetched_at: null },
    'GET /market/search': {
      results: [
        { symbol: 'NVDA', name: 'NVIDIA Corp', asset_type: 'stock' },
        { symbol: 'NVDX', name: 'T-REX 2X LONG NVIDIA', asset_type: 'etf' },
      ],
    },
    'GET /market/stocks/NVDA': stock,
    'GET /market/stocks/NVDA/history': history,
  });
  await renderRouter('./app', { initialUrl: '/research' });
  const user = userEvent.setup();

  await user.type(screen.getByLabelText('Search'), 'nvidia');

  expect(await screen.findByText('NVIDIA Corp')).toBeOnTheScreen();
  expect(screen.getByText('ETF')).toBeOnTheScreen();
  expect(calls.filter((c) => c.startsWith('GET /market/search'))).toEqual([
    'GET /market/search?q=nvidia',
  ]);

  await user.press(screen.getByText('NVIDIA Corp'));
  expect(await screen.findByText('$149.30')).toBeOnTheScreen();
});

it('shows stock detail and toggles the watchlist', async () => {
  let watched = false;
  const calls = mockApi({
    'GET /health': healthy,
    'GET /watchlist': () => ({
      body: { items: watched ? [nvda] : [], source: 'tiingo', fetched_at: null },
    }),
    'POST /watchlist': ({ body }) => {
      watched = (body as { symbol: string }).symbol === 'NVDA';
      return { status: 201, body: nvda };
    },
    'GET /market/stocks/NVDA': stock,
    'GET /market/stocks/NVDA/history': history,
  });
  await renderRouter('./app', { initialUrl: '/stock/NVDA' });

  expect(await screen.findByText('$149.30')).toBeOnTheScreen();
  expect(screen.getByText(/Daily close · Nov 25, 2026 · Tiingo/)).toBeOnTheScreen();
  expect(screen.getByRole('adjustable', { name: /NVDA 1Y ▼ −3\.91%/ })).toBeOnTheScreen();

  const user = userEvent.setup();
  await user.press(await screen.findByRole('button', { name: 'Add to watchlist' }));

  expect(await screen.findByRole('button', { name: 'Remove from watchlist' })).toBeOnTheScreen();
  expect(calls).toContain('POST /watchlist');

  // The chart's range tabs come first; the strategies section has its own period tabs.
  await user.press(screen.getAllByRole('tab', { name: '5Y' })[0]);
  await waitFor(() => expect(calls).toContain('GET /market/stocks/NVDA/history?range=5Y'));
});

it('shows summary statistics and the company description', async () => {
  mockApi({
    'GET /health': healthy,
    'GET /watchlist': { items: [], source: 'tiingo', fetched_at: null },
    'GET /market/stocks/NVDA': stock,
    'GET /market/stocks/NVDA/history': history,
  });
  await renderRouter('./app', { initialUrl: '/stock/NVDA' });

  expect(await screen.findByText('NVIDIA Corp · NASDAQ')).toBeOnTheScreen();
  expect(screen.getByText('Previous close')).toBeOnTheScreen();
  expect(screen.getByText('$155.38')).toBeOnTheScreen();
  expect(screen.getByText('52-week high')).toBeOnTheScreen();
  expect(screen.getByText('$212.19')).toBeOnTheScreen();
  expect(screen.getByText('357.59M')).toBeOnTheScreen();
  expect(screen.getByText('201.23M')).toBeOnTheScreen();
  expect(screen.getByRole('header', { name: 'About' })).toBeOnTheScreen();
  expect(screen.getByText(stock.description)).toBeOnTheScreen();
  expect(screen.getByText(/Adjusted for splits and dividends/)).toBeOnTheScreen();
});

it('shows the value under the pointer while dragging across the chart', async () => {
  mockApi({
    'GET /health': healthy,
    'GET /watchlist': { items: [], source: 'tiingo', fetched_at: null },
    'GET /market/stocks/NVDA': stock,
    'GET /market/stocks/NVDA/history': history,
  });
  await renderRouter('./app', { initialUrl: '/stock/NVDA' });
  const chart = await screen.findByTestId('price-chart');
  await fireEvent(chart.parent!, 'layout', {
    nativeEvent: { layout: { width: 300, height: 200 } },
  });

  await fireEvent(chart, 'responderGrant', { nativeEvent: { locationX: 10 } });
  expect(screen.getByText('$155.38 · Nov 24, 2026')).toBeOnTheScreen();

  await fireEvent(chart, 'responderMove', { nativeEvent: { locationX: 290 } });
  expect(screen.getByText('$149.30 · Nov 25, 2026')).toBeOnTheScreen();

  await fireEvent(chart, 'responderRelease');
  expect(screen.queryByText('$149.30 · Nov 25, 2026')).not.toBeOnTheScreen();
});

it('lets screen readers step through chart points', async () => {
  mockApi({
    'GET /health': healthy,
    'GET /watchlist': { items: [], source: 'tiingo', fetched_at: null },
    'GET /market/stocks/NVDA': stock,
    'GET /market/stocks/NVDA/history': history,
  });
  await renderRouter('./app', { initialUrl: '/stock/NVDA' });
  const chart = await screen.findByRole('adjustable');

  await fireEvent(chart, 'accessibilityAction', { nativeEvent: { actionName: 'decrement' } });

  expect(chart).toHaveAccessibilityValue({ text: '$155.38 · Nov 24, 2026' });
});

it('shows symbol not found', async () => {
  mockApi({
    'GET /health': healthy,
    'GET /watchlist': { items: [], source: 'tiingo', fetched_at: null },
    'GET /market/stocks/ZZZZ': () => ({ status: 404, body: { error: 'symbol_not_found' } }),
    'GET /market/stocks/ZZZZ/history': () => ({ status: 404, body: { error: 'symbol_not_found' } }),
  });
  await renderRouter('./app', { initialUrl: '/stock/ZZZZ' });

  expect(await screen.findByText('Symbol not found', {}, { timeout: 5000 })).toBeOnTheScreen();
});

import { act, userEvent } from '@testing-library/react-native';
import { renderRouter, screen, waitFor } from 'expo-router/testing-library';
import { Linking } from 'react-native';

import i18n from '@/i18n';
import { healthy, mockApi, nvda, nvdaFilings, nvdaFundamentals } from '@/test-utils/mockApi';

const stock = {
  ...nvda,
  exchange: 'NASDAQ',
  description: null,
  stats: null,
  currency: 'USD',
  source: 'tiingo',
  fetched_at: '2026-11-25T23:32:49Z',
};
const history = {
  symbol: 'NVDA',
  range: '1Y',
  source: 'tiingo',
  as_of: null,
  fetched_at: null,
  bars: [],
};
const market = {
  'GET /health': healthy,
  'GET /watchlist': { items: [], source: 'tiingo', fetched_at: null },
  'GET /market/stocks/NVDA': stock,
  'GET /market/stocks/NVDA/history': history,
  // Valuation is covered in valuation.test.tsx.
  'GET /valuation/NVDA': () => ({ status: 404, body: { error: 'company_not_found' } }),
  // Forecasts are covered in forecast.test.tsx.
  'GET /forecast/NVDA': () => ({ status: 422, body: { error: 'insufficient_history' } }),
  'GET /strategies/NVDA': () => ({ status: 422, body: { error: 'insufficient_history' } }),
};
const error = (status: number, code: string) => () => ({ status, body: { error: code } });

function withFinancials() {
  return mockApi({
    ...market,
    'GET /fundamentals/NVDA': nvdaFundamentals,
    'GET /fundamentals/NVDA/filings': nvdaFilings,
  });
}

beforeEach(async () => {
  await i18n.changeLanguage('en');
});

it('shows key financials with their period, filing date and source', async () => {
  withFinancials();
  await renderRouter('./app', { initialUrl: '/stock/NVDA' });

  expect(await screen.findByRole('header', { name: 'Financials' })).toBeOnTheScreen();
  expect(await screen.findByText('$215.94B')).toBeOnTheScreen();
  expect(screen.getByText('71.07%')).toBeOnTheScreen();
  expect(screen.getByText('▲ +65.47%')).toBeOnTheScreen();
  expect(screen.getByText('$4.90')).toBeOnTheScreen();
  expect(screen.getByText('$4.34T')).toBeOnTheScreen();
  expect(screen.getByText('22.49')).toBeOnTheScreen();
  expect(
    screen.getByText('FY2026 ended Jan 25, 2026 · 10-K filed Feb 25, 2026 · SEC EDGAR'),
  ).toBeOnTheScreen();
});

it('shows a dash for values the filings do not report', async () => {
  withFinancials();
  await renderRouter('./app', { initialUrl: '/stock/NVDA' });
  await screen.findByText('$215.94B');

  // Cash and long-term debt are not in this data; they are never shown as zero.
  expect(screen.getAllByText('—')).toHaveLength(2);
});

it('asks for financials after the stock, whose daily close the valuation uses', async () => {
  const calls = withFinancials();
  await renderRouter('./app', { initialUrl: '/stock/NVDA' });
  await screen.findByText('$215.94B');

  const stockCall = calls.indexOf('GET /market/stocks/NVDA');
  expect(stockCall).toBeGreaterThanOrEqual(0);
  expect(calls.indexOf('GET /fundamentals/NVDA?period=annual')).toBeGreaterThan(stockCall);
});

it('switches between annual and quarterly periods', async () => {
  const quarter = { ...nvdaFundamentals.periods[1], fiscal_year: 2027, fiscal_period: 'Q2' };
  const quarterly = { ...nvdaFundamentals, period: 'quarterly', periods: [quarter] };
  const calls = mockApi({
    ...market,
    'GET /fundamentals/NVDA': () => ({
      body: calls[calls.length - 1].endsWith('quarterly') ? quarterly : nvdaFundamentals,
    }),
    'GET /fundamentals/NVDA/filings': nvdaFilings,
  });
  await renderRouter('./app', { initialUrl: '/stock/NVDA' });
  await screen.findByText('$215.94B');

  await userEvent.setup().press(screen.getByRole('tab', { name: 'Quarterly' }));

  expect(await screen.findByText(/^Q2 FY2027 ended/)).toBeOnTheScreen();
  expect(calls).toContain('GET /fundamentals/NVDA?period=quarterly');
});

it('charts the selected metric over recent periods', async () => {
  withFinancials();
  await renderRouter('./app', { initialUrl: '/stock/NVDA' });

  const chart = await screen.findByRole('adjustable', { name: 'Revenue' });
  expect(chart).toHaveAccessibilityValue({ text: 'FY2026 · $215.94B' });
  expect(screen.getByText('FY2025')).toBeOnTheScreen();

  await userEvent.setup().press(screen.getByRole('tab', { name: 'Free cash flow' }));

  expect(screen.getByRole('adjustable', { name: 'Free cash flow' })).toHaveAccessibilityValue({
    text: 'FY2026 · $96.68B',
  });
});

it('lists reports and earnings releases, which open on SEC', async () => {
  const open = jest.spyOn(Linking, 'openURL').mockResolvedValue(undefined);
  withFinancials();
  await renderRouter('./app', { initialUrl: '/stock/NVDA' });

  const report = await screen.findByRole('link', { name: '10-Q Quarterly report Aug 26, 2026' });
  expect(screen.getByRole('link', { name: '8-K Earnings release Nov 17, 2026' })).toBeOnTheScreen();
  // Current reports that are not results stay out of the list.
  expect(screen.queryByRole('link', { name: /Nov 23, 2026/ })).toBeNull();

  await userEvent.setup().press(report);
  expect(open).toHaveBeenCalledWith(
    'https://www.sec.gov/Archives/edgar/data/1045810/000104581026000075/',
  );
});

it.each([
  ['is not an SEC registrant', error(404, 'company_not_found')],
  ['files no financial statements', () => ({ body: { ...nvdaFundamentals, periods: [] } })],
])('has no financials section for a fund that %s', async (_, fundamentals) => {
  const calls = mockApi({
    ...market,
    'GET /fundamentals/NVDA': fundamentals,
    'GET /fundamentals/NVDA/filings': { ...nvdaFilings, filings: [] },
  });
  await renderRouter('./app', { initialUrl: '/stock/NVDA' });
  expect(await screen.findByText('$149.30')).toBeOnTheScreen();

  await waitFor(() => expect(calls).toContain('GET /fundamentals/NVDA?period=annual'));
  // renderRouter uses fake timers: let the response settle and render.
  await act(() => jest.advanceTimersByTimeAsync(100));

  expect(screen.queryByRole('header', { name: 'Financials' })).toBeNull();
});

it('reports unavailable financial data with a retry', async () => {
  mockApi({
    ...market,
    'GET /fundamentals/NVDA': error(503, 'provider_unavailable'),
    'GET /fundamentals/NVDA/filings': error(503, 'provider_unavailable'),
  });
  await renderRouter('./app', { initialUrl: '/stock/NVDA' });

  // The app retries once before showing the error.
  expect(
    await screen.findByText('Financial data unavailable', {}, { timeout: 5000 }),
  ).toBeOnTheScreen();
  expect(screen.getByRole('button', { name: 'Retry' })).toBeOnTheScreen();
});

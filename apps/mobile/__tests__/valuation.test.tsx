import AsyncStorage from '@react-native-async-storage/async-storage';
import { act, fireEvent } from '@testing-library/react-native';
import { renderRouter, screen, waitFor, within } from 'expo-router/testing-library';

import i18n from '@/i18n';
import { healthy, mockApi, nvda, nvdaValuation } from '@/test-utils/mockApi';

const stock = {
  ...nvda,
  exchange: 'NASDAQ',
  description: null,
  stats: null,
  currency: 'USD',
  source: 'tiingo',
  fetched_at: '2026-11-25T23:32:49Z',
};
const market = {
  'GET /health': healthy,
  'GET /watchlist': { items: [], source: 'tiingo', fetched_at: null },
  'GET /market/stocks/NVDA': stock,
  'GET /market/stocks/NVDA/history': {
    symbol: 'NVDA',
    range: '1Y',
    source: 'tiingo',
    as_of: null,
    fetched_at: null,
    bars: [],
  },
  // Financials are covered in fundamentals.test.tsx.
  'GET /fundamentals/NVDA': () => ({ status: 404, body: { error: 'company_not_found' } }),
  'GET /fundamentals/NVDA/filings': () => ({ status: 404, body: { error: 'company_not_found' } }),
  'GET /forecast/NVDA': () => ({ status: 422, body: { error: 'insufficient_history' } }),
  'GET /strategies/NVDA': () => ({ status: 422, body: { error: 'insufficient_history' } }),
};
const error = (status: number, code: string) => () => ({ status, body: { error: code } });

const amd = {
  symbol: 'AMD',
  name: 'ADVANCED MICRO DEVICES INC',
  price: '120.0000',
  price_date: '2026-11-25',
  market_cap: '194000000000',
  pe: '40.12',
  price_to_fcf: '35.5',
  error: null,
};
const peers = (list: object[]) => ({
  symbol: 'NVDA',
  peers: list,
  pe: { median: '40.12', implied_per_share: '321.07' },
  price_to_fcf: { median: '35.5', implied_per_share: '187.09' },
  computed_at: '2026-11-26T01:00:05Z',
});

beforeEach(async () => {
  await i18n.changeLanguage('en');
  await AsyncStorage.clear();
});

/** Lets responses arrive and render. renderRouter uses fake timers. */
const settle = () => act(() => jest.advanceTimersByTimeAsync(100));

/** Types into a field and submits it. Queries the field each time: edits re-render it. */
async function enter(label: string, text: string, event = 'submitEditing') {
  await fireEvent.changeText(screen.getByLabelText(label), text);
  await fireEvent(screen.getByLabelText(label), event);
}

async function open() {
  await renderRouter('./app', { initialUrl: '/stock/NVDA' });
  return screen.findByRole('header', { name: 'Valuation' });
}

it('shows bear, base and bull values against the price', async () => {
  mockApi({ ...market, 'GET /valuation/NVDA': nvdaValuation });
  await open();

  expect(screen.getByLabelText('Base $217.78 20% growth')).toBeOnTheScreen();
  expect(screen.getByLabelText('Bear $166.26 15% growth')).toBeOnTheScreen();
  expect(screen.getByText('▼ −7.63%')).toBeOnTheScreen();
  expect(screen.getByText('▲ +57.53%')).toBeOnTheScreen();
});

it('shows sensitivity, reverse DCF and historical multiples', async () => {
  mockApi({ ...market, 'GET /valuation/NVDA': nvdaValuation });
  await open();

  expect(screen.getByRole('header', { name: 'Sensitivity' })).toBeOnTheScreen();
  expect(screen.getByText('$408.66')).toBeOnTheScreen();
  expect(screen.getByText('16.12%')).toBeOnTheScreen(); // growth implied by the price
  expect(screen.getByText('100.05%')).toBeOnTheScreen();
  expect(screen.getByText('FY2024–FY2026')).toBeOnTheScreen();
  expect(screen.getByText('22.5×')).toBeOnTheScreen(); // current P/E
  expect(screen.getByText('38.0×–51.3×')).toBeOnTheScreen();
  expect(screen.getByText('$382.15')).toBeOnTheScreen();
});

it('names its inputs, run time and source, and is not a price target', async () => {
  mockApi({ ...market, 'GET /valuation/NVDA': nvdaValuation });
  await open();

  expect(
    screen.getByText(
      /DCF from trailing-twelve-month free cash flow to Jul 26, 2026 · Computed .* · SEC EDGAR/,
    ),
  ).toBeOnTheScreen();
  expect(
    screen.getByText(/Model estimates from these assumptions, not price targets\./),
  ).toBeOnTheScreen();
});

it('recomputes with edited assumptions and can reset them', async () => {
  const edited = {
    ...nvdaValuation,
    assumptions: { ...nvdaValuation.assumptions, discount_rate: '10' },
    scenarios: nvdaValuation.scenarios.map((s) =>
      s.name === 'base' ? { ...s, per_share: '184.95', upside: '2.75' } : s,
    ),
  };
  const calls = mockApi({
    ...market,
    'GET /valuation/NVDA': () => ({
      body: calls[calls.length - 1].includes('discount_rate=10') ? edited : nvdaValuation,
    }),
  });
  await open();

  await enter('Discount rate', '10');
  await settle();

  expect(screen.getByLabelText('Base $184.95 20% growth')).toBeOnTheScreen();
  expect(calls).toContain(
    'GET /valuation/NVDA?growth=20&high_growth_years=5&fade_years=5&discount_rate=10&terminal_growth=2.5',
  );

  await fireEvent.press(screen.getByRole('button', { name: 'Reset' }));
  await settle();

  expect(screen.getByLabelText('Base $217.78 20% growth')).toBeOnTheScreen();
  expect(screen.queryByRole('button', { name: 'Reset' })).toBeNull();
});

it('rejects assumptions the model cannot use, without a request', async () => {
  const calls = mockApi({ ...market, 'GET /valuation/NVDA': nvdaValuation });
  await open();
  const requests = calls.length;

  await enter('Terminal growth', '9');
  await settle();
  expect(screen.getByText('Between -5 and 5')).toBeOnTheScreen();

  await fireEvent.changeText(screen.getByLabelText('Terminal growth'), '4');
  await enter('Discount rate', '3');
  await settle();
  expect(screen.getByText('Must be below the discount rate')).toBeOnTheScreen();

  await enter('Growth years', '2.5', 'blur');
  await settle();
  expect(screen.getByText('Enter whole years')).toBeOnTheScreen();

  expect(calls.length).toBe(requests);
});

it('explains a missing DCF and keeps the multiples', async () => {
  mockApi({
    ...market,
    'GET /valuation/NVDA': {
      ...nvdaValuation,
      dcf: null,
      unavailable: 'negative_cash_flow',
      scenarios: [],
      sensitivity: null,
    },
  });
  await open();

  expect(
    screen.getByText('Free cash flow is negative, so there is no DCF value.'),
  ).toBeOnTheScreen();
  expect(screen.queryByRole('header', { name: 'Assumptions' })).toBeNull();
  expect(screen.getByText('22.5×')).toBeOnTheScreen();
});

it.each([
  ['is not an SEC registrant', error(404, 'company_not_found')],
  [
    'has nothing to value',
    () => ({
      body: {
        ...nvdaValuation,
        dcf: null,
        unavailable: 'no_shares',
        scenarios: [],
        sensitivity: null,
        relative: {
          pe: { ...nvdaValuation.relative.pe, current: null },
          price_to_fcf: { ...nvdaValuation.relative.price_to_fcf, current: null },
          years: [],
        },
      },
    }),
  ],
])('has no valuation section for a fund that %s', async (_, valuation) => {
  const calls = mockApi({ ...market, 'GET /valuation/NVDA': valuation });
  await renderRouter('./app', { initialUrl: '/stock/NVDA' });
  expect(await screen.findByText('$149.30')).toBeOnTheScreen();

  await waitFor(() => expect(calls).toContain('GET /valuation/NVDA'));
  await settle();

  expect(screen.queryByRole('header', { name: 'Valuation' })).toBeNull();
});

it('reports unavailable data with a retry', async () => {
  mockApi({ ...market, 'GET /valuation/NVDA': error(503, 'provider_unavailable') });
  await renderRouter('./app', { initialUrl: '/stock/NVDA' });

  // The app retries once before showing the error.
  expect(
    await screen.findByText('Financial data unavailable', {}, { timeout: 5000 }),
  ).toBeOnTheScreen();
  expect(screen.getByRole('button', { name: 'Retry' })).toBeOnTheScreen();
});

// Peers -----------------------------------------------------------------------------------------

it('compares chosen peers and remembers them', async () => {
  const calls = mockApi({
    ...market,
    'GET /valuation/NVDA': nvdaValuation,
    'GET /valuation/NVDA/peers': () => ({
      body: peers([
        amd,
        {
          ...amd,
          symbol: 'ZZZZ',
          name: null,
          pe: null,
          price_to_fcf: null,
          error: 'company_not_found',
        },
      ]),
    }),
  });
  await open();

  await enter('Add peer symbol', 'amd');
  await enter('Add peer symbol', 'zzzz');
  await settle();

  expect(screen.getByText('ADVANCED MICRO DEVICES INC')).toBeOnTheScreen();
  expect(calls).toContain('GET /valuation/NVDA/peers?symbols=AMD&symbols=ZZZZ');
  expect(screen.getByLabelText('P/E 40.1×')).toBeOnTheScreen();
  expect(screen.getByText('No SEC financial statements')).toBeOnTheScreen();
  const atPe = screen.getByText('At peer P/E').parent;
  expect(within(atPe!).getByText('$321.07')).toBeOnTheScreen();
  expect(await AsyncStorage.getItem('peers:NVDA')).toBe('["AMD","ZZZZ"]');

  await fireEvent.press(screen.getByRole('button', { name: 'Remove ZZZZ' }));
  await settle();

  expect(screen.queryByText('ZZZZ')).toBeNull();
  expect(await AsyncStorage.getItem('peers:NVDA')).toBe('["AMD"]');
});

it('loads remembered peers and rejects invalid symbols', async () => {
  await AsyncStorage.setItem('peers:NVDA', '["AMD"]');
  const calls = mockApi({
    ...market,
    'GET /valuation/NVDA': nvdaValuation,
    'GET /valuation/NVDA/peers': peers([amd]),
  });
  await open();

  expect(await screen.findByText('ADVANCED MICRO DEVICES INC')).toBeOnTheScreen();
  expect(calls).toContain('GET /valuation/NVDA/peers?symbols=AMD');

  await enter('Add peer symbol', 'not a symbol');
  await settle();

  expect(screen.getByText('Not a valid symbol')).toBeOnTheScreen();
  expect(await AsyncStorage.getItem('peers:NVDA')).toBe('["AMD"]');
});

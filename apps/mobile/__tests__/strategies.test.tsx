import { act, fireEvent } from '@testing-library/react-native';
import { renderRouter, screen } from 'expo-router/testing-library';

import { sameAssumptions, validateAssumptions } from '@/features/strategies/assumptions';
import i18n from '@/i18n';
import { healthy, mockApi, nvda, nvdaStrategies } from '@/test-utils/mockApi';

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
  'GET /forecast/NVDA': () => ({ status: 422, body: { error: 'insufficient_history' } }),
};

const settle = () => act(() => jest.advanceTimersByTimeAsync(100));

beforeEach(async () => {
  await i18n.changeLanguage('en');
});

async function open() {
  await renderRouter('./app', { initialUrl: '/stock/NVDA' });
  await screen.findByText('Final value');
}

it('compares the benchmark strategies after costs', async () => {
  const calls = mockApi({ ...market, 'GET /strategies/NVDA': nvdaStrategies });
  await open();

  expect(calls).toContain(
    'GET /strategies/NVDA?years=5&mode=staged&months=12&fee=3&slippage=0.05&dip=10',
  );
  expect(screen.getByText('Buy & hold')).toBeOnTheScreen();
  expect(screen.getByText('$40,021.50')).toBeOnTheScreen();
  expect(screen.getByText('▲ +300.22%')).toBeOnTheScreen();
  expect(screen.getByText('$36.60')).toBeOnTheScreen(); // DCA: 12 trades of costs
  expect(
    screen.getByText(
      /\$10,000\.00 at the start · DCA over 12 months · dip buys 20\.00% of it after each fall\sDividends reinvested · closes Nov 26, 2021 – Nov 25, 2026 · Tiingo/,
    ),
  ).toBeOnTheScreen();
  expect(screen.getByText(/survivorship bias/)).toBeOnTheScreen();
});

it('changes the period and the cost assumptions', async () => {
  const calls = mockApi({ ...market, 'GET /strategies/NVDA': nvdaStrategies });
  await open();

  await fireEvent.press(screen.getByRole('tab', { name: '10Y' }));
  await fireEvent.changeText(screen.getByLabelText('Fee per trade'), '0');
  await fireEvent(screen.getByLabelText('Fee per trade'), 'submitEditing');
  await settle();

  expect(calls).toContain(
    'GET /strategies/NVDA?years=10&mode=staged&months=12&fee=3&slippage=0.05&dip=10',
  );
  expect(calls).toContain(
    'GET /strategies/NVDA?years=10&mode=staged&months=12&fee=0&slippage=0.05&dip=10',
  );

  await fireEvent.press(screen.getByRole('button', { name: 'Reset' }));
  await settle();
  expect(screen.queryByRole('button', { name: 'Reset' })).toBeNull();
});

it('switches between staged, whole-period and monthly funding', async () => {
  const monthly = {
    ...nvdaStrategies,
    mode: 'monthly',
    months: 60,
    monthly: '500.00',
    contributed: '30000.00',
    tranche: null,
  };
  const calls = mockApi({
    ...market,
    'GET /strategies/NVDA': () => ({
      body: calls[calls.length - 1].includes('mode=monthly') ? monthly : nvdaStrategies,
    }),
  });
  await open();

  await fireEvent.press(screen.getByRole('tab', { name: '24 mo' }));
  await fireEvent.press(screen.getByRole('tab', { name: 'Whole period' }));
  expect(screen.queryByRole('tab', { name: '24 mo' })).toBeNull(); // months apply to staged only
  await fireEvent.press(screen.getByRole('tab', { name: 'Monthly' }));
  await fireEvent.changeText(screen.getByLabelText('Monthly amount'), '1000');
  await fireEvent(screen.getByLabelText('Monthly amount'), 'submitEditing');
  await settle();

  expect(calls).toContain(
    'GET /strategies/NVDA?years=5&mode=staged&months=24&fee=3&slippage=0.05&dip=10',
  );
  expect(calls).toContain('GET /strategies/NVDA?years=5&mode=full&fee=3&slippage=0.05&dip=10');
  expect(calls).toContain(
    'GET /strategies/NVDA?years=5&mode=monthly&monthly=1000&fee=3&slippage=0.05&dip=10',
  );
  expect(
    screen.getByText(/\$500\.00 a month for 60 months \(\$30,000\.00\) · DCA buys on arrival/),
  ).toBeOnTheScreen();
});

it('rejects assumptions outside the limits without asking the server', async () => {
  const calls = mockApi({ ...market, 'GET /strategies/NVDA': nvdaStrategies });
  await open();
  const requests = calls.length;

  await fireEvent.changeText(screen.getByLabelText('Buy after a fall of'), '95');
  await fireEvent(screen.getByLabelText('Buy after a fall of'), 'submitEditing');
  await settle();

  expect(screen.getByText('Between 1 and 90')).toBeOnTheScreen();
  expect(calls.length).toBe(requests);
});

it('explains when the period is longer than the price history', async () => {
  mockApi({
    ...market,
    'GET /strategies/NVDA': () => ({ status: 422, body: { error: 'insufficient_history' } }),
  });
  await renderRouter('./app', { initialUrl: '/stock/NVDA' });

  expect(await screen.findByText('Not enough price history for this period')).toBeOnTheScreen();
});

it('validates assumptions like the API', () => {
  const ok = { fee: '$2.5', slippage: '0.1', dip: '15', monthly: '500' };
  expect(validateAssumptions(ok)).toEqual({
    assumptions: { fee: '2.5', slippage: '0.1', dip: '15', monthly: '500' },
    errors: {},
  });
  expect(validateAssumptions({ ...ok, fee: '1.234' }).errors.fee?.key).toBe(
    'strategies.errors.number',
  );
  expect(validateAssumptions({ ...ok, slippage: '6' }).errors.slippage?.params).toEqual({
    min: '0',
    max: '5',
  });
  expect(validateAssumptions({ ...ok, monthly: '0' }).errors.monthly?.key).toBe(
    'strategies.errors.range',
  );
  expect(validateAssumptions({ ...ok, dip: '-1' }).assumptions).toBeNull();
  expect(
    sameAssumptions(
      { fee: '3', slippage: '0.05', dip: '10', monthly: '500' },
      { fee: '3.00', slippage: '.05', dip: '10.0', monthly: '500.00' },
    ),
  ).toBe(true);
});

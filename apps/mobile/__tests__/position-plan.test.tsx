import { act, fireEvent } from '@testing-library/react-native';
import { renderRouter, screen } from 'expo-router/testing-library';

import i18n from '@/i18n';
import { healthy, mockApi, nvda, nvdaStrategies } from '@/test-utils/mockApi';

const settle = () => act(() => jest.advanceTimersByTimeAsync(100));

beforeEach(async () => {
  await i18n.changeLanguage('en');
});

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
  'GET /strategies/NVDA': nvdaStrategies,
  // Other sections are covered in their own tests.
  'GET /fundamentals/NVDA': () => ({ status: 404, body: { error: 'company_not_found' } }),
  'GET /fundamentals/NVDA/filings': () => ({ status: 404, body: { error: 'company_not_found' } }),
  'GET /valuation/NVDA': () => ({ status: 404, body: { error: 'company_not_found' } }),
  'GET /forecast/NVDA': () => ({ status: 422, body: { error: 'insufficient_history' } }),
};

const outcome = (gain: string) => ({
  shares: '10',
  average_cost: '140.5000',
  cash: '10000.00',
  value: '1493.00',
  gain,
  exposure: '13.09',
});

const scenario = {
  steps: [
    {
      price: '134.37',
      amount: '2000',
      invested: '2000.00',
      limited_by: null,
      after: { shares: '24.88427476', average_cost: '136.8341', cash: '8000.00' },
      exposure: '29.32',
    },
    {
      price: '119.44',
      amount: '2000',
      invested: '1500.00',
      limited_by: 'exposure',
      after: { shares: '37.44', average_cost: '131.0897', cash: '6500.00' },
      exposure: '39.21',
    },
  ],
  levels: [
    {
      price: '149.3000',
      change: '0.00',
      outcomes: { hold: outcome('88.00'), plan: outcome('88.00'), now: outcome('-12.00') },
    },
    {
      price: '59.7200',
      change: '-60.00',
      outcomes: { hold: outcome('-807.80'), plan: outcome('-2671.40'), now: outcome('-1900.00') },
    },
  ],
};

const holding = {
  symbol: 'NVDA',
  name: 'NVIDIA Corp',
  currency: 'USD',
  quantity: '10',
  average_cost: '140.5000',
};

it('plans purchases at lower prices from the recorded position', async () => {
  const sent: unknown[] = [];
  const calls = mockApi({
    ...market,
    'GET /portfolio': { holdings: [holding] },
    'POST /portfolio/scenario': ({ body }) => {
      sent.push(body);
      return { body: scenario };
    },
  });
  await renderRouter('./app', { initialUrl: '/stock/NVDA' });
  await screen.findByText('Final value');
  expect(calls).not.toContain('GET /portfolio'); // nothing is asked until the plan opens

  await fireEvent.press(screen.getByRole('button', { name: 'Position plan' }));
  await settle();

  expect(sent[0]).toEqual({
    price: '149.3000',
    budget: '11405.00',
    shares: '10',
    average_cost: '140.5',
    cash: '10000',
    steps: [
      { price: '134.37', amount: '2000' },
      { price: '119.44', amount: '2000' },
      { price: '104.51', amount: '2000' },
    ],
    max_exposure: '100',
    min_cash: '0',
  });
  // Average cost after the first target.
  expect(await screen.findByText('$136.83')).toBeOnTheScreen();
  expect(screen.getByText('Exposure limit reached at $119.44')).toBeOnTheScreen();
  expect(screen.getByText('$59.72 ▼ −60.00%')).toBeOnTheScreen();
  expect(screen.getByText('−$2,671.40')).toBeOnTheScreen();
  expect(
    screen.getByText(/A calculation from your inputs, not a recommendation/),
  ).toBeOnTheScreen();

  await fireEvent.changeText(screen.getByLabelText('Target 1 (USD)'), '150');
  await fireEvent(screen.getByLabelText('Target 1 (USD)'), 'submitEditing');
  expect(screen.getByText("Below today's price")).toBeOnTheScreen();
  expect(sent).toHaveLength(1);

  await fireEvent.changeText(screen.getByLabelText('Target 1 (USD)'), '140');
  await fireEvent.changeText(screen.getByLabelText('Max exposure'), '50');
  await fireEvent(screen.getByLabelText('Max exposure'), 'submitEditing');
  await settle();
  expect(sent[1]).toMatchObject({
    max_exposure: '50',
    steps: [{ price: '140', amount: '2000' }, {}, {}],
  });
});

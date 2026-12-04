import { act, fireEvent } from '@testing-library/react-native';
import { renderRouter, screen } from 'expo-router/testing-library';

import i18n from '@/i18n';
import { healthy, mockApi, nvda } from '@/test-utils/mockApi';

const settle = () => act(() => jest.advanceTimersByTimeAsync(400));

beforeEach(async () => {
  await i18n.changeLanguage('en');
});

const empty = {
  base_currency: 'AUD',
  transactions: 0,
  holdings: [],
  totals: {
    holdings_value: '0.00',
    cash: '0.00',
    cash_weight: null,
    total_value: '0.00',
    cost: '0.00',
    gain: '0.00',
    gain_pct: null,
    realized: '0.00',
    deposited: '0.00',
  },
  fx_rates: [],
  fx_missing: [],
  risk: null,
  risk_unavailable: null,
  concentration: null,
  prices_as_of: null,
  source: 'tiingo',
};

const holding = {
  symbol: 'NVDA',
  name: 'NVIDIA Corp',
  currency: 'USD',
  quantity: '10',
  average_cost: '140.5000',
  cost: '1405.00',
  cost_base: '2107.50',
  price: '149.3000',
  price_date: '2026-11-25',
  value: '1493.00',
  value_base: '2388.80',
  gain: '88.00',
  gain_pct: '6.26',
  gain_base: '281.30',
  weight: '23.23',
};

const portfolio = {
  ...empty,
  transactions: 2,
  holdings: [holding],
  totals: {
    holdings_value: '2388.80',
    cash: '7892.50',
    cash_weight: '76.77',
    total_value: '10281.30',
    cost: '2107.50',
    gain: '281.30',
    gain_pct: '13.35',
    realized: '0.00',
    deposited: '10000.00',
  },
  fx_rates: [
    { currency: 'USD', rate: '1.6', as_of: '2026-11-25', entered_at: '2026-11-26T01:00:00Z' },
  ],
  risk: {
    observations: 251,
    data_from: '2025-11-25',
    data_as_of: '2026-11-25',
    volatility: '12.34',
    max_drawdown: '8.90',
    var: '1.20',
    var_amount: '123.38',
    cvar: '1.80',
  },
  concentration: { largest: '23.23', largest_symbol: 'NVDA', effective_holdings: '1.00' },
  prices_as_of: '2026-11-25',
};

const buy = {
  id: 2,
  kind: 'buy',
  trade_date: '2026-01-05',
  symbol: 'NVDA',
  quantity: '10',
  price: '140',
  fee: '5.00',
  amount: null,
  currency: 'USD',
  fx_rate: '1.5',
  cash_change: '-2107.50',
  created_at: '2026-01-05T00:00:00Z',
  updated_at: '2026-01-05T00:00:00Z',
};

const deposit = {
  ...buy,
  id: 1,
  kind: 'deposit',
  trade_date: '2026-01-02',
  symbol: null,
  quantity: null,
  price: null,
  fee: null,
  amount: '10000.00',
  currency: 'AUD',
  fx_rate: '1',
  cash_change: '10000.00',
};

const stock = {
  ...nvda,
  exchange: 'NASDAQ',
  description: null,
  stats: null,
  currency: 'USD',
  source: 'tiingo',
  fetched_at: '2026-11-25T23:32:49Z',
};

const routes = {
  'GET /health': healthy,
  'GET /watchlist': { items: [], source: 'tiingo', fetched_at: null },
  'GET /portfolio': portfolio,
  'GET /portfolio/transactions': { base_currency: 'AUD', transactions: [buy, deposit] },
  'GET /market/stocks/NVDA': stock,
};

async function open(url = '/portfolio') {
  await renderRouter('./app', { initialUrl: url });
}

it('starts empty with a choice of base currency', async () => {
  const calls = mockApi({
    ...routes,
    'GET /portfolio': empty,
    'GET /portfolio/transactions': { base_currency: 'AUD', transactions: [] },
    'PATCH /portfolio': () => ({ status: 204 }),
  });
  await open();

  expect(await screen.findByText('No transactions')).toBeOnTheScreen();
  expect(screen.getByRole('tab', { name: 'AUD', selected: true })).toBeOnTheScreen();
  await fireEvent.press(screen.getByRole('tab', { name: 'USD' }));
  await settle();

  expect(calls).toContain('PATCH /portfolio');
  expect(screen.getByRole('button', { name: 'Add transaction' })).toBeOnTheScreen();
});

it('shows value, holdings, risk and transactions in the base currency', async () => {
  mockApi(routes);
  await open();

  expect(await screen.findByText('A$10,281.30')).toBeOnTheScreen();
  expect(screen.getByText('▲ +13.35%')).toBeOnTheScreen();
  expect(screen.getByText('+A$281.30')).toBeOnTheScreen(); // unrealized gain
  expect(screen.getByText('10 sh · avg $140.50')).toBeOnTheScreen();
  expect(screen.getAllByText('A$2,388.80')).toHaveLength(2); // holdings total and the row
  expect(screen.getByText('23.23% of total')).toBeOnTheScreen();
  expect(screen.getByLabelText('AUD per USD')).toHaveDisplayValue('1.6');
  expect(screen.getByText('1.20% · A$123.38')).toBeOnTheScreen();
  expect(screen.getByText('NVDA · 23.23%')).toBeOnTheScreen();
  expect(
    screen.getByText(
      "Today's holdings over closes Nov 25, 2025 – Nov 25, 2026 · Tiingo · exchange-rate changes not included",
    ),
  ).toBeOnTheScreen();
  expect(screen.getByText('Buy NVDA')).toBeOnTheScreen();
  expect(screen.getByText('Jan 5, 2026 · 10 @ $140.00')).toBeOnTheScreen();
  expect(screen.getByText('−A$2,107.50')).toBeOnTheScreen();
  expect(screen.getByText('+A$10,000.00')).toBeOnTheScreen();
  expect(screen.getByText('Daily close · Nov 25, 2026 · Tiingo')).toBeOnTheScreen();
});

it('asks for a missing exchange rate and saves it', async () => {
  const calls = mockApi({
    ...routes,
    'GET /portfolio': {
      ...portfolio,
      holdings: [{ ...holding, value_base: null, gain_base: null, weight: null }],
      totals: { ...portfolio.totals, total_value: null, holdings_value: null, gain: null },
      fx_rates: [],
      fx_missing: ['USD'],
      risk: null,
      risk_unavailable: 'fx_rate_missing',
      concentration: null,
    },
    'PUT /portfolio/fx/USD': ({ body }) => ({
      body: { currency: 'USD', ...(body as object), entered_at: '2026-11-26T01:00:00Z' },
    }),
  });
  await open();

  expect(await screen.findByText('Enter the USD rate to value holdings in AUD')).toBeOnTheScreen();
  expect(screen.getByText('$1,493.00')).toBeOnTheScreen(); // value in the trading currency
  expect(screen.getByText('Enter the exchange rates to measure risk')).toBeOnTheScreen();

  await fireEvent.changeText(screen.getByLabelText('AUD per USD'), 'x');
  await fireEvent(screen.getByLabelText('AUD per USD'), 'submitEditing');
  expect(screen.getByText('Must be above 0')).toBeOnTheScreen();
  await fireEvent.changeText(screen.getByLabelText('AUD per USD'), '1.55');
  await fireEvent(screen.getByLabelText('AUD per USD'), 'submitEditing');
  await settle();

  expect(calls).toContain('PUT /portfolio/fx/USD');
  const put = (global.fetch as jest.Mock).mock.calls.find(([url]) =>
    String(url).endsWith('/portfolio/fx/USD'),
  );
  expect(JSON.parse(put?.[1].body)).toMatchObject({ rate: '1.55' });
});

it('records a purchase once, with the exchange rate of the day', async () => {
  const posted: Record<string, string>[] = [];
  mockApi({
    ...routes,
    'POST /portfolio/transactions': ({ body }) => {
      posted.push(body as Record<string, string>);
      return { status: 201, body: buy };
    },
  });
  await open();
  await screen.findByText('Buy NVDA');

  await fireEvent.press(screen.getByRole('button', { name: 'Add transaction' }));
  expect(await screen.findByLabelText('Symbol')).toBeOnTheScreen();
  await fireEvent.press(screen.getByRole('button', { name: 'Save' }));
  expect(screen.getByText('Enter a symbol')).toBeOnTheScreen();
  expect(posted).toEqual([]);

  await fireEvent.changeText(screen.getByLabelText('Date'), '2026-01-05');
  await fireEvent.changeText(screen.getByLabelText('Symbol'), 'nvda');
  await settle();
  expect(await screen.findByText('NVIDIA Corp')).toBeOnTheScreen();
  await fireEvent.changeText(screen.getByLabelText('Quantity'), '10');
  await fireEvent.changeText(screen.getByLabelText('Price (USD)'), '140');
  await fireEvent.changeText(screen.getByLabelText('Fee (USD)'), '5');
  await fireEvent.press(screen.getByRole('button', { name: 'Save' }));
  expect(screen.getByText('Enter a number')).toBeOnTheScreen(); // the AUD per USD rate
  await fireEvent.changeText(screen.getByLabelText('AUD per USD'), '1.5');
  await fireEvent.press(screen.getByRole('button', { name: 'Save' }));
  await settle();

  expect(posted).toHaveLength(1);
  const { request_id: requestId, ...body } = posted[0];
  expect(body).toEqual({
    kind: 'buy',
    trade_date: '2026-01-05',
    symbol: 'NVDA',
    quantity: '10',
    price: '140',
    fee: '5',
    fx_rate: '1.5',
  });
  expect(requestId.length).toBeGreaterThanOrEqual(8);
  expect(await screen.findByText('Buy NVDA')).toBeOnTheScreen(); // back on the portfolio
});

it('explains a sale of more shares than held', async () => {
  mockApi({
    ...routes,
    'POST /portfolio/transactions': () => ({
      status: 409,
      body: { error: 'insufficient_shares' },
    }),
  });
  await open('/transaction');
  await screen.findByLabelText('Symbol');

  await fireEvent.press(screen.getByRole('tab', { name: 'Sell' }));
  await fireEvent.changeText(screen.getByLabelText('Date'), '2026-02-02');
  await fireEvent.changeText(screen.getByLabelText('Symbol'), 'NVDA');
  await settle();
  await fireEvent.changeText(screen.getByLabelText('Quantity'), '50');
  await fireEvent.changeText(screen.getByLabelText('Price (USD)'), '160');
  await fireEvent.changeText(screen.getByLabelText('AUD per USD'), '1.5');
  await fireEvent.press(screen.getByRole('button', { name: 'Save' }));
  await settle();

  expect(screen.getByText('This would sell more shares than held')).toBeOnTheScreen();
});

it('edits and deletes a recorded transaction', async () => {
  const calls = mockApi({
    ...routes,
    'PUT /portfolio/transactions/1': ({ body }) => ({ body: { ...deposit, ...(body as object) } }),
    'DELETE /portfolio/transactions/1': () => ({ status: 204 }),
  });
  await open();
  await fireEvent.press(await screen.findByText('Deposit'));

  expect(await screen.findByLabelText('Amount (AUD)')).toHaveDisplayValue('10000.00');
  await fireEvent.changeText(screen.getByLabelText('Amount (AUD)'), '12000');
  await fireEvent.press(screen.getByRole('button', { name: 'Save' }));
  await settle();
  expect(calls).toContain('PUT /portfolio/transactions/1');

  await fireEvent.press(await screen.findByText('Deposit'));
  await fireEvent.press(await screen.findByRole('button', { name: 'Delete' }));
  expect(calls).not.toContain('DELETE /portfolio/transactions/1');
  await fireEvent.press(screen.getByRole('button', { name: 'Confirm delete' }));
  await settle();
  expect(calls).toContain('DELETE /portfolio/transactions/1');
});

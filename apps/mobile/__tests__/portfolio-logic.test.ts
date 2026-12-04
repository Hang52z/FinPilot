import { formatQuantity, formatSignedMoney } from '@/features/portfolio/format';
import { defaultPlan, validatePlan } from '@/features/portfolio/plan';
import {
  draftFrom,
  emptyDraft,
  todayInNewYork,
  validateTransaction,
  type Draft,
} from '@/features/portfolio/transaction';
import type { Transaction } from '@/services/portfolio';

const TODAY = '2026-11-25';
const trade: Draft = {
  ...emptyDraft(TODAY),
  symbol: ' nvda ',
  quantity: '10',
  price: '140.5',
  fee: '',
  fxRate: '1.52',
};

describe('transaction drafts', () => {
  it('builds the API body of a trade', () => {
    expect(validateTransaction(trade, true, TODAY).body).toEqual({
      kind: 'buy',
      trade_date: TODAY,
      symbol: 'NVDA',
      quantity: '10',
      price: '140.5',
      fee: '0',
      fx_rate: '1.52',
    });
    expect(validateTransaction(trade, false, TODAY).body).not.toHaveProperty('fx_rate');
  });

  it('builds the API body of a deposit', () => {
    const draft: Draft = { ...trade, kind: 'deposit', amount: '500.5' };
    expect(validateTransaction(draft, true, TODAY).body).toEqual({
      kind: 'deposit',
      trade_date: TODAY,
      amount: '500.5',
    });
  });

  it('rejects what the API would', () => {
    const errors = (patch: Partial<Draft>, needsFx = true) =>
      validateTransaction({ ...trade, ...patch }, needsFx, TODAY).errors;

    expect(errors({ date: '2026-11-26' })).toEqual({ date: 'transaction.errors.date' });
    expect(errors({ date: '2026-02-30' })).toEqual({ date: 'transaction.errors.date' });
    expect(errors({ symbol: '' })).toEqual({ symbol: 'transaction.errors.symbol' });
    expect(errors({ quantity: '0' })).toEqual({ quantity: 'transaction.errors.positive' });
    expect(errors({ quantity: '1.123456789' })).toEqual({ quantity: 'transaction.errors.number' });
    expect(errors({ fee: '1.234' })).toEqual({ fee: 'transaction.errors.number' });
    expect(errors({ fxRate: '' })).toEqual({ fxRate: 'transaction.errors.number' });
    expect(errors({ fxRate: '' }, false)).toEqual({});
    expect(errors({ kind: 'withdrawal', amount: '' })).toEqual({
      amount: 'transaction.errors.number',
    });
  });

  it('fills the form from a recorded trade', () => {
    const recorded: Transaction = {
      id: 1,
      kind: 'sell',
      trade_date: '2026-02-02',
      symbol: 'NVDA',
      quantity: '5',
      price: '160',
      fee: '0.00',
      amount: null,
      currency: 'USD',
      fx_rate: '1.48',
      cash_change: '1184.00',
      created_at: '',
      updated_at: '',
    };
    expect(draftFrom(recorded, 'AUD')).toMatchObject({ kind: 'sell', fee: '', fxRate: '1.48' });
    expect(draftFrom(recorded, 'USD').fxRate).toBe('');
  });

  it('dates trades in New York', () => {
    // 10:00 in Sydney on 26 November is still 25 November in New York.
    expect(todayInNewYork(new Date('2026-11-25T23:00:00Z'))).toBe('2026-11-25');
    expect(todayInNewYork(new Date('2026-11-26T06:00:00Z'))).toBe('2026-11-26');
  });
});

describe('position plans', () => {
  it('starts from the recorded holding', () => {
    expect(defaultPlan(100, { quantity: '10', average_cost: '120.0000' })).toEqual({
      budget: '11200.00',
      cash: '10000',
      shares: '10',
      averageCost: '120',
      maxExposure: '100',
      minCash: '0',
      targets: [
        { price: '90.00', amount: '2000' },
        { price: '80.00', amount: '2000' },
        { price: '70.00', amount: '2000' },
      ],
    });
    expect(defaultPlan(100)).toMatchObject({ shares: '0', averageCost: '', budget: '10000.00' });
  });

  it('checks the inputs as the API will', () => {
    const plan = defaultPlan(100, { quantity: '10', average_cost: '120' });
    const errors = (patch: object) => validatePlan({ ...plan, ...patch }, '100').errors;
    const targets = (rows: { price: string; amount: string }[]) => errors({ targets: rows });

    expect(validatePlan(plan, '100').body?.steps).toHaveLength(3);
    expect(errors({ averageCost: '' })).toEqual({ averageCost: 'plan.errors.averageCost' });
    expect(errors({ maxExposure: '120' })).toEqual({ maxExposure: 'plan.errors.percent' });
    expect(errors({ budget: '0' })).toEqual({ budget: 'plan.errors.positive' });
    expect(targets([{ price: '100', amount: '1' }])).toEqual({ price0: 'plan.errors.belowPrice' });
    expect(
      targets([
        { price: '90', amount: '1' },
        { price: '90.0', amount: '1' },
      ]),
    ).toEqual({ price1: 'plan.errors.duplicate' });
    expect(targets([{ price: '', amount: '' }])).toEqual({ price0: 'plan.errors.target' });
    expect(targets([{ price: '90', amount: '' }])).toEqual({ amount0: 'plan.errors.number' });
  });
});

it('formats quantities and signed money', () => {
  expect(formatQuantity('10', 'en')).toBe('10');
  expect(formatQuantity('0.12345678', 'en')).toBe('0.12345678');
  expect(formatSignedMoney('-2107.5', 'AUD', 'en')).toBe('−A$2,107.50');
  expect(formatSignedMoney('12', 'AUD', 'en')).toBe('+A$12.00');
  expect(formatSignedMoney('0', 'AUD', 'en')).toBe('A$0.00');
});

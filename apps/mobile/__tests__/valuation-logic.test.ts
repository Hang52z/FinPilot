import { sameAssumptions, toDraft, validate } from '@/features/valuation/assumptions';
import {
  formatMultiple,
  formatRate,
  isEmpty,
  peerErrorKey,
  peerSymbol,
} from '@/features/valuation/format';
import { nvdaValuation } from '@/test-utils/mockApi';
import type { Valuation } from '@/services/valuation';

const data = nvdaValuation as unknown as Valuation;
const draft = toDraft(data.assumptions);

describe('validate', () => {
  it('accepts values within the limits', () => {
    const result = validate({ ...draft, growth: ' 12.5 ', fade_years: '0' }, data.limits);
    expect(result.errors).toEqual({});
    expect(result.assumptions).toEqual({
      growth: '12.5',
      high_growth_years: 5,
      fade_years: 0,
      discount_rate: '9',
      terminal_growth: '2.5',
    });
  });

  it('reports each invalid field', () => {
    const result = validate(
      {
        ...draft,
        growth: 'abc',
        high_growth_years: '20',
        fade_years: '1.5',
        discount_rate: '1.234',
      },
      data.limits,
    );
    expect(result.assumptions).toBeNull();
    expect(result.errors).toEqual({
      growth: { key: 'valuation.errors.number' },
      high_growth_years: { key: 'valuation.errors.range', params: { min: '1', max: '15' } },
      fade_years: { key: 'valuation.errors.wholeYears' },
      discount_rate: { key: 'valuation.errors.number' },
    });
  });

  it('requires terminal growth below the discount rate', () => {
    expect(
      validate({ ...draft, terminal_growth: '4', discount_rate: '4' }, data.limits).errors,
    ).toEqual({ terminal_growth: { key: 'valuation.errors.belowDiscount' } });
    expect(
      validate({ ...draft, terminal_growth: '3.99', discount_rate: '4' }, data.limits).errors,
    ).toEqual({});
  });
});

it('compares assumptions by value', () => {
  expect(sameAssumptions(data.defaults, { ...data.defaults, discount_rate: '9.0' })).toBe(true);
  expect(sameAssumptions(data.defaults, { ...data.defaults, fade_years: 4 })).toBe(false);
});

it('formats rates and multiples', () => {
  expect(formatRate('9', 'en')).toBe('9%');
  expect(formatRate('2.5', 'en')).toBe('2.5%');
  expect(formatRate('-7.25', 'en')).toBe('-7.25%');
  expect(formatMultiple('22.49', 'en')).toBe('22.5×');
});

it('normalizes peer symbols', () => {
  expect(peerSymbol(' brk.b ')).toBe('BRK.B');
  expect(peerSymbol('not a symbol')).toBeNull();
  expect(peerSymbol('')).toBeNull();
});

it('names peer errors', () => {
  expect(peerErrorKey('company_not_found')).toBe('valuation.peers.noFinancials');
  expect(peerErrorKey('symbol_not_found')).toBe('errors.symbolNotFound');
  expect(peerErrorKey('provider_unavailable')).toBe('errors.financialsUnavailable');
});

it('knows when there is nothing to value', () => {
  expect(isEmpty(data)).toBe(false);
  const empty = {
    ...data,
    dcf: null,
    relative: {
      pe: { ...data.relative.pe, current: null },
      price_to_fcf: { ...data.relative.price_to_fcf, current: null },
      years: [],
    },
  };
  expect(isEmpty(empty)).toBe(true);
});

import i18n from '@/i18n';
import { barGeometry } from '@/features/fundamentals/bars';
import {
  filingKind,
  formatMoney,
  formatPercent,
  fundamentalsErrorKey,
  periodLabel,
} from '@/features/fundamentals/format';
import { ApiError } from '@/services/api';
import type { Filing } from '@/services/fundamentals';

const filing = (form: string, items: string[] = []): Filing => ({
  accession: '1',
  form,
  filed: '2026-08-26',
  report_date: null,
  accepted_at: null,
  items,
  url: 'https://www.sec.gov/',
});

beforeEach(async () => {
  await i18n.changeLanguage('en');
});

describe('formatting', () => {
  it('shortens company-sized amounts', () => {
    expect(formatMoney('215938000000', 'USD', 'en')).toBe('$215.94B');
    expect(formatMoney('-5855000000', 'USD', 'en')).toBe('-$5.86B');
  });

  it('formats percent values', () => {
    expect(formatPercent('71.07', 'en')).toBe('71.07%');
  });

  it('labels periods by the fiscal calendar', () => {
    expect(periodLabel({ fiscal_year: 2026, fiscal_period: 'FY' }, i18n.t)).toBe('FY2026');
    expect(periodLabel({ fiscal_year: 2027, fiscal_period: 'Q2' }, i18n.t)).toBe('Q2 FY2027');
  });
});

describe('filingKind', () => {
  it('keeps reports and earnings releases', () => {
    expect(filingKind(filing('10-K'))).toBe('fundamentals.filing.annual');
    expect(filingKind(filing('10-Q/A'))).toBe('fundamentals.filing.quarterly');
    expect(filingKind(filing('8-K', ['2.02', '9.01']))).toBe('fundamentals.filing.earnings');
  });

  it('skips other current reports', () => {
    expect(filingKind(filing('8-K', ['5.02']))).toBeNull();
  });
});

describe('fundamentalsErrorKey', () => {
  it('names financial data when SEC is unavailable', () => {
    expect(fundamentalsErrorKey(new ApiError(503, 'provider_unavailable'))).toBe(
      'errors.financialsUnavailable',
    );
    expect(fundamentalsErrorKey(new ApiError(0, 'network'))).toBe('errors.serverUnreachable');
  });
});

describe('barGeometry', () => {
  const box = { width: 100, height: 50, gap: 2 };

  it('scales from zero and hangs negative bars below the baseline', () => {
    const { bars, baseline } = barGeometry([30, -10, null, 10], box);

    expect(baseline).toBe(37.5);
    expect(bars[0]).toEqual({ x: 1, y: 0, width: 23, height: 37.5 });
    expect(bars[1]).toEqual({ x: 26, y: 37.5, width: 23, height: 12.5 });
    expect(bars[2]).toBeNull();
  });

  it('finds the bar under a position', () => {
    const { indexAt } = barGeometry([1, 2, 3, 4], box);
    expect([indexAt(0), indexAt(30), indexAt(99), indexAt(500)]).toEqual([0, 1, 3, 3]);
  });

  it('keeps an all-zero series on the baseline', () => {
    const { bars } = barGeometry([0, 0], box);
    expect(bars.map((b) => b?.height)).toEqual([0, 0]);
  });
});

import type { TFunction } from 'i18next';

import { errorKey } from '@/features/market/format';
import type { TranslationKey } from '@/i18n';
import { ApiError } from '@/services/api';
import type { Filing, Period } from '@/services/fundamentals';

const SOURCES: Record<string, string> = { sec: 'SEC EDGAR' };

export const fundamentalsSource = (source: string) => SOURCES[source] ?? source;

/** Company-sized amounts in short form, e.g. "215938000000" → "$215.94B". */
export function formatMoney(value: string, currency: string, locale: string): string {
  return new Intl.NumberFormat(locale, {
    style: 'currency',
    currency,
    notation: 'compact',
    maximumFractionDigits: 2,
  }).format(Number(value));
}

/** Values arrive in percent, e.g. "71.07" → "71.07%". */
export function formatPercent(value: string, locale: string): string {
  return new Intl.NumberFormat(locale, {
    style: 'percent',
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(Number(value) / 100);
}

export function formatRatio(value: string, locale: string): string {
  return new Intl.NumberFormat(locale, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(Number(value));
}

/** "FY2026" or "Q2 FY2027", following the company's own fiscal calendar. */
export function periodLabel(period: Pick<Period, 'fiscal_year' | 'fiscal_period'>, t: TFunction) {
  const { fiscal_year: year, fiscal_period: fp } = period;
  return fp && fp !== 'FY'
    ? t('fundamentals.quarterLabel', { quarter: fp, year })
    : t('fundamentals.yearLabel', { year });
}

/** Kind of a filing shown in the timeline; null for current reports that are not results. */
export function filingKind(filing: Filing): TranslationKey | null {
  const form = filing.form.replace('/A', '');
  if (form === '10-K' || form === '10-KT') return 'fundamentals.filing.annual';
  if (form === '10-Q' || form === '10-QT') return 'fundamentals.filing.quarterly';
  if (form === '8-K' && filing.items.includes('2.02')) return 'fundamentals.filing.earnings';
  return null;
}

/** Like `errorKey`, but names financial data instead of market data. */
export function fundamentalsErrorKey(error: unknown): TranslationKey {
  const code = error instanceof ApiError ? error.code : 'unknown';
  if (code === 'provider_unavailable' || code === 'provider_not_configured') {
    return 'errors.financialsUnavailable';
  }
  return errorKey(error);
}

export function isCompanyNotFound(error: unknown): boolean {
  return error instanceof ApiError && error.code === 'company_not_found';
}

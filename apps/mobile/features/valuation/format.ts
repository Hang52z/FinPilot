import { fundamentalsErrorKey } from '@/features/fundamentals/format';
import type { TranslationKey } from '@/i18n';
import { ApiError } from '@/services/api';
import type { Valuation } from '@/services/valuation';

/** A rate given in percent, with only the decimals it needs: "9" → "9%", "2.5" → "2.5%". */
export function formatRate(value: string, locale: string): string {
  return new Intl.NumberFormat(locale, { style: 'percent', maximumFractionDigits: 2 }).format(
    Number(value) / 100,
  );
}

/** A multiple such as P/E: "22.49" → "22.5×". */
export function formatMultiple(value: string, locale: string): string {
  return `${new Intl.NumberFormat(locale, { maximumFractionDigits: 1, minimumFractionDigits: 1 }).format(Number(value))}×`;
}

export const UNAVAILABLE: Record<NonNullable<Valuation['unavailable']>, TranslationKey> = {
  no_shares: 'valuation.unavailable.noShares',
  no_cash_flow: 'valuation.unavailable.noCashFlow',
  negative_cash_flow: 'valuation.unavailable.negativeCashFlow',
};

const SYMBOL = /^[A-Z0-9.-]{1,10}$/;

/** Normalizes a typed peer symbol; null when it cannot be a symbol. */
export function peerSymbol(text: string): string | null {
  const symbol = text.trim().toUpperCase();
  return SYMBOL.test(symbol) ? symbol : null;
}

/** Nothing to show: no DCF and no multiple from any source. */
export function isEmpty(v: Valuation): boolean {
  const { pe, price_to_fcf: pfcf, years } = v.relative;
  return (
    v.dcf === null &&
    pe.current === null &&
    pfcf.current === null &&
    years.every((y) => y.pe === null && y.price_to_fcf === null)
  );
}

/** Message for a peer that could not be loaded, from its backend error code. */
export function peerErrorKey(code: string): TranslationKey {
  if (code === 'company_not_found') return 'valuation.peers.noFinancials';
  return fundamentalsErrorKey(new ApiError(0, code));
}

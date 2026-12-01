import type { TranslationKey } from '@/i18n';
import { ApiError } from '@/services/api';

/** Message for errors specific to forecasts; null for the general ones. */
export function forecastErrorKey(error: unknown): TranslationKey | null {
  if (error instanceof ApiError && error.code === 'insufficient_history') {
    return 'forecast.insufficientHistory';
  }
  return null;
}

/** Model parameters vary in scale (0.00002 to 2597), so show four significant digits. */
export function formatParameter(value: number, locale: string): string {
  return new Intl.NumberFormat(locale, { maximumSignificantDigits: 4 }).format(value);
}

const PRICE = /^\d+(\.\d{1,4})?$/;

/** A typed target price as the API expects it, or null when it is not a positive price. */
export function targetPrice(text: string): string | null {
  const value = text.trim().replace(/^\$/, '');
  return PRICE.test(value) && Number(value) > 0 ? value : null;
}

import type { TranslationKey } from '@/i18n';
import { ApiError } from '@/services/api';
import type { Assumptions } from '@/services/strategies';

export type FieldKey = keyof Assumptions;
export type FieldError = { key: TranslationKey; params?: { min: string; max: string } };

/** The API's limits: fee per trade and monthly amount in money; slippage and dip in percent. */
export const LIMITS: Record<FieldKey, { min: string; max: string; pattern: RegExp }> = {
  fee: { min: '0', max: '100', pattern: /^\d+(\.\d{1,2})?$/ },
  slippage: { min: '0', max: '5', pattern: /^\d+(\.\d{1,2})?$/ },
  dip: { min: '1', max: '90', pattern: /^\d+(\.\d)?$/ },
  monthly: { min: '0.01', max: '100000', pattern: /^\d+(\.\d{1,2})?$/ },
};

/** Checks typed assumptions against the API's limits, so mistakes show at once. */
export function validateAssumptions(draft: Assumptions): {
  assumptions: Assumptions | null;
  errors: Partial<Record<FieldKey, FieldError>>;
} {
  const errors: Partial<Record<FieldKey, FieldError>> = {};
  const assumptions = { ...draft };
  for (const key of Object.keys(LIMITS) as FieldKey[]) {
    const { min, max, pattern } = LIMITS[key];
    const text = draft[key].trim().replace(/^\$/, '');
    assumptions[key] = text;
    if (!pattern.test(text)) {
      errors[key] = { key: 'strategies.errors.number' };
    } else if (Number(text) < Number(min) || Number(text) > Number(max)) {
      errors[key] = { key: 'strategies.errors.range', params: { min, max } };
    }
  }
  return Object.keys(errors).length > 0 ? { assumptions: null, errors } : { assumptions, errors };
}

/** Same values, regardless of how the numbers are written ("3" and "3.00"). */
export function sameAssumptions(a: Assumptions, b: Assumptions): boolean {
  return (Object.keys(LIMITS) as FieldKey[]).every((k) => Number(a[k]) === Number(b[k]));
}

/** Message for errors specific to strategies; null for the general ones. */
export function strategiesErrorKey(error: unknown): TranslationKey | null {
  if (error instanceof ApiError && error.code === 'insufficient_history') {
    return 'strategies.insufficientHistory';
  }
  return null;
}

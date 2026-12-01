import type { TranslationKey } from '@/i18n';
import type { AssumptionKey, Assumptions, Bounds } from '@/services/valuation';

/** Text being edited in each assumption field. */
export type Draft = Record<AssumptionKey, string>;
export type FieldError = { key: TranslationKey; params?: { min: string; max: string } };

const YEARS: readonly AssumptionKey[] = ['high_growth_years', 'fade_years'];
const NUMBER = /^-?\d+(\.\d{1,2})?$/;
const WHOLE = /^\d+$/;

export const isYears = (key: AssumptionKey) => YEARS.includes(key);

export function toDraft(a: Assumptions): Draft {
  return {
    growth: a.growth,
    high_growth_years: String(a.high_growth_years),
    fade_years: String(a.fade_years),
    discount_rate: a.discount_rate,
    terminal_growth: a.terminal_growth,
  };
}

/**
 * Checks a draft against the API's limits and the model's constraint (terminal growth below the
 * discount rate), so mistakes show at once. The API checks the same rules.
 */
export function validate(
  draft: Draft,
  limits: Record<AssumptionKey, Bounds>,
): { assumptions: Assumptions | null; errors: Partial<Record<AssumptionKey, FieldError>> } {
  const errors: Partial<Record<AssumptionKey, FieldError>> = {};
  for (const key of Object.keys(draft) as AssumptionKey[]) {
    const text = draft[key].trim();
    const { min, max } = limits[key];
    if (!(isYears(key) ? WHOLE : NUMBER).test(text)) {
      errors[key] = {
        key: isYears(key) ? 'valuation.errors.wholeYears' : 'valuation.errors.number',
      };
    } else if (Number(text) < Number(min) || Number(text) > Number(max)) {
      errors[key] = { key: 'valuation.errors.range', params: { min, max } };
    }
  }
  if (
    !errors.terminal_growth &&
    !errors.discount_rate &&
    Number(draft.terminal_growth) >= Number(draft.discount_rate)
  ) {
    errors.terminal_growth = { key: 'valuation.errors.belowDiscount' };
  }
  if (Object.keys(errors).length > 0) return { assumptions: null, errors };
  return {
    assumptions: {
      growth: draft.growth.trim(),
      high_growth_years: Number(draft.high_growth_years),
      fade_years: Number(draft.fade_years),
      discount_rate: draft.discount_rate.trim(),
      terminal_growth: draft.terminal_growth.trim(),
    },
    errors,
  };
}

/** Same values, regardless of how the numbers are written ("9" and "9.0"). */
export function sameAssumptions(a: Assumptions, b: Assumptions): boolean {
  return (Object.keys(a) as AssumptionKey[]).every((k) => Number(a[k]) === Number(b[k]));
}

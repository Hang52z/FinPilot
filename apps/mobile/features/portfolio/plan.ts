import type { TranslationKey } from '@/i18n';
import type { ScenarioBody } from '@/services/portfolio';

export const TARGET_ROWS = 3;
const DEFAULT_CASH = 10000;
const DEFAULT_AMOUNT = '2000';
const DEFAULT_DROPS = [0.9, 0.8, 0.7];

type Target = { price: string; amount: string };
export type PlanDraft = {
  budget: string;
  cash: string;
  shares: string;
  averageCost: string;
  maxExposure: string;
  minCash: string;
  targets: Target[];
};
export type PlanField = Exclude<keyof PlanDraft, 'targets'> | `price${number}` | `amount${number}`;
export type PlanErrors = Partial<Record<PlanField, TranslationKey>>;

const MONEY = /^\d+(\.\d{1,2})?$/;
const PRICE = /^\d+(\.\d{1,6})?$/;
const SHARES = /^\d+(\.\d{1,8})?$/;

/** Starting values: the recorded holding when there is one, targets 10%, 20%, 30% lower. */
export function defaultPlan(
  price: number,
  holding?: { quantity: string; average_cost: string },
): PlanDraft {
  const shares = holding ? holding.quantity : '0';
  const averageCost = holding ? String(Number(Number(holding.average_cost).toFixed(2))) : '';
  const invested = holding ? Number(shares) * Number(averageCost) : 0;
  return {
    budget: (DEFAULT_CASH + invested).toFixed(2),
    cash: String(DEFAULT_CASH),
    shares,
    averageCost,
    maxExposure: '100',
    minCash: '0',
    targets: DEFAULT_DROPS.map((d) => ({ price: (price * d).toFixed(2), amount: DEFAULT_AMOUNT })),
  };
}

/** Checks the plan as the API will. */
export function validatePlan(
  draft: PlanDraft,
  price: string,
): { body: ScenarioBody | null; errors: PlanErrors } {
  const errors: PlanErrors = {};
  const check = (field: PlanField, value: string, pattern: RegExp, positive: boolean) => {
    if (!pattern.test(value)) errors[field] = 'plan.errors.number';
    else if (positive && Number(value) <= 0) errors[field] = 'plan.errors.positive';
  };
  const v = {
    budget: draft.budget.trim(),
    cash: draft.cash.trim(),
    shares: draft.shares.trim() || '0',
    averageCost: draft.averageCost.trim() || '0',
    maxExposure: draft.maxExposure.trim(),
    minCash: draft.minCash.trim() || '0',
  };
  check('budget', v.budget, MONEY, true);
  check('cash', v.cash, MONEY, false);
  check('shares', v.shares, SHARES, false);
  check('averageCost', v.averageCost, PRICE, false);
  if (!errors.averageCost && Number(v.shares) > 0 && Number(v.averageCost) <= 0) {
    errors.averageCost = 'plan.errors.averageCost';
  }
  check('maxExposure', v.maxExposure, MONEY, true);
  if (!errors.maxExposure && Number(v.maxExposure) > 100)
    errors.maxExposure = 'plan.errors.percent';
  check('minCash', v.minCash, MONEY, false);

  const steps: ScenarioBody['steps'] = [];
  draft.targets.forEach((target, i) => {
    const p = target.price.trim();
    const a = target.amount.trim();
    if (!p && !a) return;
    check(`price${i}`, p, PRICE, true);
    check(`amount${i}`, a, MONEY, true);
    if (!errors[`price${i}`]) {
      if (Number(p) >= Number(price)) errors[`price${i}`] = 'plan.errors.belowPrice';
      else if (steps.some((s) => Number(s.price) === Number(p))) {
        errors[`price${i}`] = 'plan.errors.duplicate';
      }
    }
    steps.push({ price: p, amount: a });
  });
  if (steps.length === 0) errors.price0 = 'plan.errors.target';

  if (Object.keys(errors).length > 0) return { body: null, errors };
  return {
    body: {
      price,
      budget: v.budget,
      shares: v.shares,
      average_cost: v.averageCost,
      cash: v.cash,
      steps,
      max_exposure: v.maxExposure,
      min_cash: v.minCash,
    },
    errors,
  };
}

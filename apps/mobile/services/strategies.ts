import { apiGet } from './api';

export type StrategyName = 'buy_and_hold' | 'dca' | 'dip_buying';
export const PERIODS = [1, 3, 5, 10] as const;
export type Period = (typeof PERIODS)[number];
/** How the money arrives: a capital bought over some months or the whole period, or monthly. */
export const MODES = ['staged', 'full', 'monthly'] as const;
export type Mode = (typeof MODES)[number];
export const STAGED_MONTHS = [6, 12, 24] as const;
export type StagedMonths = (typeof STAGED_MONTHS)[number];

/** Fee per trade and monthly amount in the price currency; slippage and dip in percent. */
export type Assumptions = { fee: string; slippage: string; dip: string; monthly: string };
export const DEFAULT_ASSUMPTIONS: Assumptions = {
  fee: '3',
  slippage: '0.05',
  dip: '10',
  monthly: '500',
};

/** Money in `currency`; returns and risk in percent. */
export type Strategy = {
  strategy: StrategyName;
  final_value: string;
  contributed: string;
  invested: string;
  trades: number;
  costs: string;
  total_return: string;
  /** Money-weighted (IRR); the CAGR when all money is there from the start. */
  annual_return: string;
  max_drawdown: string;
  sharpe: string | null;
  sortino: string | null;
  cvar: string;
};

export type Strategies = {
  symbol: string;
  currency: string;
  years: number;
  mode: Mode;
  /** DCA purchases: over `months` (staged) or one per month of the period. */
  months: number;
  monthly: string | null;
  /** Total money each strategy receives. */
  contributed: string;
  /** Percent of the capital per dip buy; null when monthly. */
  tranche: string | null;
  fee: string;
  slippage: string;
  dip: string;
  data_from: string;
  data_as_of: string;
  strategies: Strategy[];
  source: string;
};

export function getStrategies(
  symbol: string,
  years: Period,
  mode: Mode,
  months: StagedMonths,
  { fee, slippage, dip, monthly }: Assumptions,
) {
  const query = new URLSearchParams({ years: String(years), mode });
  if (mode === 'staged') query.set('months', String(months));
  if (mode === 'monthly') query.set('monthly', monthly);
  for (const [k, v] of Object.entries({ fee, slippage, dip })) query.set(k, v);
  return apiGet<Strategies>(`/strategies/${encodeURIComponent(symbol)}?${query}`);
}

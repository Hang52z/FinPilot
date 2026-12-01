import { apiGet } from './api';
import type { ReportedValue } from './fundamentals';

/** Model assumptions. Rates are percents, e.g. "9" for 9%. */
export type Assumptions = {
  growth: string;
  high_growth_years: number;
  fade_years: number;
  discount_rate: string;
  terminal_growth: string;
};
export type AssumptionKey = keyof Assumptions;
export const ASSUMPTION_KEYS: readonly AssumptionKey[] = [
  'growth',
  'high_growth_years',
  'fade_years',
  'discount_rate',
  'terminal_growth',
];

export type Bounds = { min: string; max: string };

export type Scenario = {
  name: 'bear' | 'base' | 'bull';
  growth: string;
  per_share: string;
  upside: string | null;
};

export type MultipleSummary = {
  current: string | null;
  median: string | null;
  low: string | null;
  high: string | null;
  implied_per_share: string | null;
};

export type Valuation = {
  symbol: string;
  name: string;
  currency: string;
  price: string | null;
  price_date: string | null;
  shares: { reported: ReportedValue; date: string; split_adjusted: string } | null;
  base_cash_flow: { value: string; basis: 'ttm' | 'annual'; end: string } | null;
  net_cash: {
    value: string;
    end: string;
    cash: ReportedValue | null;
    debt: ReportedValue | null;
  } | null;
  assumptions: Assumptions;
  defaults: Assumptions;
  limits: Record<AssumptionKey, Bounds>;
  dcf: {
    per_share: string;
    upside: string | null;
    enterprise_value: string;
    equity_value: string;
    terminal_value: string;
    terminal_present_value: string;
    years: { year: number; growth: string; cash_flow: string; present_value: string }[];
  } | null;
  /** Why `dcf` is null. */
  unavailable: 'no_shares' | 'no_cash_flow' | 'negative_cash_flow' | null;
  scenarios: Scenario[];
  sensitivity: {
    discount_rates: string[];
    terminal_growths: string[];
    per_share: (string | null)[][];
  } | null;
  reverse_dcf: {
    implied_growth: string | null;
    revenue_cagr_3y: string | null;
    revenue_cagr_5y: string | null;
    fcf_cagr_3y: string | null;
  };
  relative: {
    pe: MultipleSummary;
    price_to_fcf: MultipleSummary;
    years: {
      fiscal_year: number;
      end: string;
      price: string | null;
      market_cap: string | null;
      pe: string | null;
      price_to_fcf: string | null;
    }[];
  };
  source: string;
  fetched_at: string | null;
  computed_at: string;
};

export type Peer = {
  symbol: string;
  name: string | null;
  price: string | null;
  price_date: string | null;
  market_cap: string | null;
  pe: string | null;
  price_to_fcf: string | null;
  /** Backend error code when this peer could not be loaded. */
  error: string | null;
};

export type PeerSummary = { median: string | null; implied_per_share: string | null };

export type Peers = {
  symbol: string;
  peers: Peer[];
  pe: PeerSummary;
  price_to_fcf: PeerSummary;
  computed_at: string;
};

/** Without `assumptions`, the API uses its defaults. */
export function getValuation(symbol: string, assumptions?: Assumptions | null) {
  const query = assumptions
    ? '?' + new URLSearchParams(ASSUMPTION_KEYS.map((k) => [k, String(assumptions[k])]))
    : '';
  return apiGet<Valuation>(`/valuation/${encodeURIComponent(symbol)}${query}`);
}

export function getPeers(symbol: string, symbols: string[]) {
  const query = new URLSearchParams(symbols.map((s) => ['symbols', s]));
  return apiGet<Peers>(`/valuation/${encodeURIComponent(symbol)}/peers?${query}`);
}

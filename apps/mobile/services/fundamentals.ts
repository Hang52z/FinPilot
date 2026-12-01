import { apiGet } from './api';

/** A reported value; `accession` identifies the SEC filing it comes from. */
export type ReportedValue = {
  value: string;
  concept: string;
  accession: string;
  derived: boolean;
};

export const PERIODS = ['annual', 'quarterly'] as const;
export type PeriodKind = (typeof PERIODS)[number];

/** One fiscal period. `end` is the report period; `filed` is when it was first filed. */
export type Period = {
  fiscal_year: number;
  fiscal_period: string | null;
  start: string;
  end: string;
  filed: string;
  form: string;
  accession: string;
  revenue: ReportedValue | null;
  gross_profit: ReportedValue | null;
  operating_income: ReportedValue | null;
  net_income: ReportedValue | null;
  eps_diluted: ReportedValue | null;
  diluted_shares: ReportedValue | null;
  operating_cash_flow: ReportedValue | null;
  capital_expenditure: ReportedValue | null;
  free_cash_flow: ReportedValue | null;
  cash: ReportedValue | null;
  long_term_debt: ReportedValue | null;
  /** Percent, e.g. "71.07". */
  gross_margin: string | null;
  operating_margin: string | null;
  revenue_growth: string | null;
  earnings_growth: string | null;
};

export type Valuation = {
  price: string | null;
  price_date: string | null;
  shares_outstanding: ReportedValue | null;
  shares_date: string | null;
  market_cap: string | null;
  ttm_end: string | null;
  ttm_net_income: string | null;
  ttm_free_cash_flow: string | null;
  pe: string | null;
  price_to_fcf: string | null;
};

export type Fundamentals = {
  symbol: string;
  cik: number;
  name: string;
  currency: 'USD';
  period: PeriodKind;
  /** Oldest first. */
  periods: Period[];
  valuation: Valuation;
  source: string;
  fetched_at: string | null;
};

export type Filing = {
  accession: string;
  form: string;
  filed: string;
  report_date: string | null;
  accepted_at: string | null;
  items: string[];
  url: string;
};

/** Newest first. */
export type Filings = {
  symbol: string;
  cik: number;
  filings: Filing[];
  source: string;
  fetched_at: string | null;
};

const path = (symbol: string) => encodeURIComponent(symbol);

export const getFundamentals = (symbol: string, period: PeriodKind) =>
  apiGet<Fundamentals>(`/fundamentals/${path(symbol)}?period=${period}`);
export const getFilings = (symbol: string) =>
  apiGet<Filings>(`/fundamentals/${path(symbol)}/filings`);

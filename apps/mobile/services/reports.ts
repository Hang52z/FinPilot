import { apiGet } from './api';

export type ReportStock = {
  symbol: string;
  name?: string;
  currency?: string;
  close?: string | null;
  date?: string | null;
  change_pct?: string | null;
  /** False: the price did not update for this market day. */
  fresh: boolean;
  /** Machine code when the stock could not be loaded at all. */
  error?: string;
  forecast?: {
    horizon: number;
    model: string;
    p5: string;
    p50: string;
    p95: string;
    probability_of_loss: string;
    downside_probability: string;
    validated: boolean;
  } | null;
  forecast_error?: string;
  /** New since the previous report; null when the company has no SEC filings (e.g. ETFs). */
  filings?: { form: string; filed: string; items: string[]; url: string }[] | null;
};

export type ReportPortfolio = {
  base_currency: string;
  total_value: string | null;
  unrealized_gain: string | null;
  unrealized_gain_pct: string | null;
  cash: string | null;
  volatility: string | null;
  largest: string | null;
  largest_weight: string | null;
  prices_as_of: string | null;
};

export type Report = {
  market_date: string;
  status: 'running' | 'complete' | 'failed';
  error: string | null;
  stocks: number;
  finished_at: string | null;
  data: {
    market_date: string;
    generated_at?: string;
    source?: string;
    stocks: ReportStock[];
    portfolio?: ReportPortfolio | null;
    alerts?: number[];
  } | null;
  summary: string | null;
  summary_error: string | null;
  /** Numbers in the summary that the report data does not contain. */
  summary_unsupported: string[];
  model: string | null;
  input_tokens: number;
  output_tokens: number;
};

export const getLatestReport = () => apiGet<Report>('/reports/latest');
export const getReport = (date: string) => apiGet<Report>(`/reports/${date}`);

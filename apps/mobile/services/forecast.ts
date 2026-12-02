import { apiGet, apiPost } from './api';

export const MODELS = ['garch', 'gbm', 'bootstrap', 'random_walk'] as const;
export type Model = (typeof MODELS)[number];
export const HORIZONS = [7, 30, 90, 180] as const;
export type Horizon = (typeof HORIZONS)[number];

/** Prices at the 5th, 25th, 50th, 75th and 95th percentiles of simulated paths. */
export type Quantiles = { p5: string; p25: string; p50: string; p75: string; p95: string };
export type Band = Quantiles & { day: number };

export type Forecast = {
  symbol: string;
  model: Model;
  used_model: Model;
  /** Why `used_model` differs from `model`. */
  fallback: string | null;
  horizon: number;
  paths: number;
  seed: number;
  price: string;
  data_from: string;
  /** Data cut-off: the last close used. */
  data_as_of: string;
  statistics: {
    observations: number;
    mean_daily_return: string;
    annual_volatility: string;
    rolling_volatility_21d: string | null;
    rolling_volatility_63d: string | null;
    skewness: string;
    excess_kurtosis: string;
    max_drawdown: string;
    current_drawdown: string;
    outliers: number;
    gaps: number;
  };
  parameters: Record<string, number>;
  quantiles: Quantiles;
  bands: Band[];
  /** Percents. */
  expected_return: string;
  volatility: string;
  probability_of_loss: string;
  downside_probability: string;
  var: string;
  cvar: string;
  max_drawdown: { p50: string; p95: string };
  target: { price: string; end_probability: string; touch_probability: string } | null;
  /** The latest backtest found this model calibrated and no worse than a random walk here. */
  validated: boolean;
  source: string;
  created_at: string;
};

export function getForecast(
  symbol: string,
  { model, horizon, target }: { model: Model; horizon: Horizon; target?: string | null },
) {
  const query = new URLSearchParams({ model, horizon: String(horizon) });
  if (target) query.set('target', target);
  return apiGet<Forecast>(`/forecast/${encodeURIComponent(symbol)}?${query}`);
}

/** Forecasts scored against outcomes. Errors in percentage points of return; coverage percents. */
export type Metrics = {
  count: number;
  mae: string;
  rmse: string;
  crps: string;
  brier: string;
  coverage_50: string;
  coverage_90: string;
  /** Null for models without drift. */
  directional_accuracy: string | null;
};

export type BacktestRun = {
  version: string;
  seed: number;
  paths: number;
  /** Trading days between forecast origins. */
  step: number;
  data_from: string;
  data_as_of: string;
  first_origin: string;
  /** First test origin; earlier origins are the validation period. */
  split_on: string;
  last_origin: string;
  origins: number;
  fallbacks: number;
  horizons: {
    horizon: number;
    /** Chosen on the validation period. */
    selected: Model;
    models: {
      model: Model;
      validation: Metrics | null;
      test: Metrics | null;
      validated: boolean;
    }[];
  }[];
  started_at: string;
  finished_at: string;
};

export type Backtest = {
  symbol: string;
  /** Of the latest attempt; `run` is the latest complete one. */
  status: 'none' | 'running' | 'complete' | 'failed';
  run: BacktestRun | null;
  /** `run` uses the latest close. */
  current: boolean;
  /** Stored forecasts whose horizon has passed. */
  live: { model: Model; horizon: number; metrics: Metrics }[];
  source: string;
};

const backtestPath = (symbol: string) => `/forecast/${encodeURIComponent(symbol)}/backtest`;
export const getBacktest = (symbol: string) => apiGet<Backtest>(backtestPath(symbol));
export const startBacktest = (symbol: string) => apiPost<Backtest>(backtestPath(symbol), undefined);

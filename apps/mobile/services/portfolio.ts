import { apiDelete, apiGet, apiPatch, apiPost, apiPut } from './api';

export const KINDS = ['buy', 'sell', 'deposit', 'withdrawal'] as const;
export type Kind = (typeof KINDS)[number];
export const BASE_CURRENCIES = ['AUD', 'USD', 'CNY', 'HKD', 'EUR', 'GBP'] as const;

/** Trades: quantity, price and fee in `currency`; cash: amount in the base currency. */
export type Transaction = {
  id: number;
  kind: Kind;
  trade_date: string;
  symbol: string | null;
  quantity: string | null;
  price: string | null;
  fee: string | null;
  amount: string | null;
  currency: string;
  /** Base currency per unit of `currency`. */
  fx_rate: string;
  /** Effect on cash, base currency. */
  cash_change: string;
  created_at: string;
  updated_at: string;
};

export type Transactions = { base_currency: string; transactions: Transaction[] };

export type TransactionBody = {
  kind: Kind;
  trade_date: string;
  symbol?: string;
  quantity?: string;
  price?: string;
  fee?: string;
  amount?: string;
  fx_rate?: string;
};

/** `currency` amounts and base-currency (`*_base`) amounts; null without a price or rate. */
export type Holding = {
  symbol: string;
  name: string;
  currency: string;
  quantity: string;
  average_cost: string;
  cost: string;
  cost_base: string;
  price: string | null;
  price_date: string | null;
  value: string | null;
  value_base: string | null;
  gain: string | null;
  gain_pct: string | null;
  gain_base: string | null;
  /** Percent of the total value. */
  weight: string | null;
};

export type FxRate = { currency: string; rate: string; as_of: string; entered_at: string };

/** Today's holdings over the past year; percent, `var_amount` in the base currency. */
export type Risk = {
  observations: number;
  data_from: string;
  data_as_of: string;
  volatility: string;
  max_drawdown: string;
  var: string;
  var_amount: string;
  cvar: string;
};

export type RiskUnavailable =
  'prices_missing' | 'fx_rate_missing' | 'insufficient_history' | 'no_value';

export type Portfolio = {
  base_currency: string;
  transactions: number;
  holdings: Holding[];
  /** Base currency; values null when a holding has no price or rate. */
  totals: {
    holdings_value: string | null;
    cash: string;
    cash_weight: string | null;
    total_value: string | null;
    cost: string;
    gain: string | null;
    gain_pct: string | null;
    realized: string;
    deposited: string;
  };
  fx_rates: FxRate[];
  fx_missing: string[];
  risk: Risk | null;
  risk_unavailable: RiskUnavailable | null;
  concentration: { largest: string; largest_symbol: string; effective_holdings: string } | null;
  prices_as_of: string | null;
  source: string;
};

export const getPortfolio = () => apiGet<Portfolio>('/portfolio');
export const setBaseCurrency = (base_currency: string) => apiPatch('/portfolio', { base_currency });
export const setFxRate = (currency: string, rate: string, as_of: string) =>
  apiPut<FxRate>(`/portfolio/fx/${currency}`, { rate, as_of });

export const getTransactions = () => apiGet<Transactions>('/portfolio/transactions');
/** `requestId` is chosen once per new transaction, so a retried request records it once. */
export const createTransaction = (body: TransactionBody, requestId: string) =>
  apiPost<Transaction>('/portfolio/transactions', { ...body, request_id: requestId });
export const updateTransaction = (id: number, body: TransactionBody) =>
  apiPut<Transaction>(`/portfolio/transactions/${id}`, body);
export const deleteTransaction = (id: number) => apiDelete(`/portfolio/transactions/${id}`);

// Position scenario: stateless, one currency (the stock's).

export type ScenarioBody = {
  price: string;
  budget: string;
  shares: string;
  average_cost: string;
  cash: string;
  steps: { price: string; amount: string }[];
  /** Percent of the budget. */
  max_exposure: string;
  min_cash: string;
};

export type ScenarioStrategy = 'hold' | 'plan' | 'now';
export const SCENARIO_STRATEGIES: ScenarioStrategy[] = ['hold', 'plan', 'now'];

export type Scenario = {
  /** Highest target first. */
  steps: {
    price: string;
    amount: string;
    invested: string;
    limited_by: 'cash' | 'exposure' | null;
    after: { shares: string; average_cost: string | null; cash: string };
    exposure: string;
  }[];
  /** Today's price, each target, then half the lowest price. */
  levels: {
    price: string;
    change: string;
    outcomes: Record<
      ScenarioStrategy,
      {
        shares: string;
        average_cost: string | null;
        cash: string;
        value: string;
        gain: string;
        exposure: string;
      }
    >;
  }[];
};

export const getScenario = (body: ScenarioBody) => apiPost<Scenario>('/portfolio/scenario', body);

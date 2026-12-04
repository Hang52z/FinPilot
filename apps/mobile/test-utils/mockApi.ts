type Event = { event: string; data: unknown };
type Result = {
  status?: number;
  body?: unknown;
  /** Server-sent events, delivered one per read. */
  events?: Event[];
  /** Keep the stream open after the events until the request is aborted. */
  hold?: boolean;
};
type Handler = (init: { method: string; body: unknown }) => Result;

/** A response body that hands out one event per read, like a network stream. */
function eventStream(events: Event[], hold: boolean, signal?: AbortSignal | null) {
  const chunks = events.map((e) =>
    new TextEncoder().encode(`event: ${e.event}\ndata: ${JSON.stringify(e.data)}\n\n`),
  );
  const aborted = () => Object.assign(new Error('Aborted'), { name: 'AbortError' });
  return {
    getReader: () => ({
      read: async (): Promise<{ value?: Uint8Array; done: boolean }> => {
        await Promise.resolve();
        if (signal?.aborted) throw aborted();
        const value = chunks.shift();
        if (value) return { value, done: false };
        if (!hold) return { done: true };
        return new Promise((_, reject) =>
          signal?.addEventListener('abort', () => reject(aborted())),
        );
      },
    }),
  };
}

/** Routes `fetch` calls by "METHOD /path" (path after /api/v1, without query) to handlers. */
export function mockApi(routes: Record<string, Handler | object>) {
  const calls: string[] = [];
  global.fetch = jest.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET';
    const full = String(url).split('/api/v1')[1];
    const path = full.split('?')[0];
    calls.push(`${method} ${full}`);
    const route = routes[`${method} ${path}`];
    if (route === undefined) throw new TypeError(`Network request failed: ${method} ${path}`);
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    const result: Result =
      typeof route === 'function' ? (route as Handler)({ method, body }) : { body: route };
    const status = result.status ?? 200;
    return {
      ok: status < 400,
      status,
      json: async () => result.body ?? null,
      body: result.events ? eventStream(result.events, result.hold ?? false, init?.signal) : null,
    } as unknown as Response;
  }) as jest.Mock;
  return calls;
}

export const healthy = { status: 'ok', database: 'ok', version: '0.1.0' };

export const nvda = {
  symbol: 'NVDA',
  name: 'NVIDIA Corp',
  last_close: { date: '2026-11-25', close: '149.3000', change: '-6.0800', change_pct: '-3.91' },
};

const reported = (value: string, concept: string, derived = false) => ({
  value,
  concept,
  accession: '0001045810-26-000021',
  derived,
});

const notReported = {
  gross_profit: null,
  operating_income: null,
  diluted_shares: null,
  operating_cash_flow: null,
  capital_expenditure: null,
  cash: null,
  long_term_debt: null,
  gross_margin: null,
  operating_margin: null,
  revenue_growth: null,
  earnings_growth: null,
};

/** NVIDIA's reported FY2025 and FY2026 figures, shaped as the API returns them. */
export const nvdaFundamentals = {
  symbol: 'NVDA',
  cik: 1045810,
  name: 'NVIDIA CORP',
  currency: 'USD',
  period: 'annual',
  source: 'sec',
  fetched_at: '2026-11-26T01:00:00Z',
  periods: [
    {
      ...notReported,
      fiscal_year: 2025,
      fiscal_period: 'FY',
      start: '2024-01-29',
      end: '2025-01-26',
      filed: '2025-02-26',
      form: '10-K',
      accession: '0001045810-25-000023',
      revenue: reported('130497000000', 'Revenues'),
      net_income: reported('72880000000', 'NetIncomeLoss'),
      eps_diluted: reported('2.94', 'EarningsPerShareDiluted'),
      free_cash_flow: reported('60853000000', 'OperatingCashFlow - Capex', true),
    },
    {
      ...notReported,
      fiscal_year: 2026,
      fiscal_period: 'FY',
      start: '2025-01-27',
      end: '2026-01-25',
      filed: '2026-02-25',
      form: '10-K',
      accession: '0001045810-26-000021',
      revenue: reported('215938000000', 'Revenues'),
      net_income: reported('120067000000', 'NetIncomeLoss'),
      eps_diluted: reported('4.9', 'EarningsPerShareDiluted'),
      free_cash_flow: reported('96676000000', 'OperatingCashFlow - Capex', true),
      gross_margin: '71.07',
      operating_margin: '60.38',
      revenue_growth: '65.47',
      earnings_growth: '64.75',
    },
  ],
  valuation: {
    price: '180.0000',
    price_date: '2026-11-25',
    shares_outstanding: reported('24100000000', 'EntityCommonStockSharesOutstanding'),
    shares_date: '2026-08-21',
    market_cap: '4338000000000',
    ttm_end: '2026-07-26',
    ttm_net_income: '192879000000',
    ttm_free_cash_flow: '127006000000',
    pe: '22.49',
    price_to_fcf: '34.16',
  },
};

const filing = (accession: string, form: string, filed: string, items: string[] = []) => ({
  accession,
  form,
  filed,
  report_date: null,
  accepted_at: null,
  items,
  url: `https://www.sec.gov/Archives/edgar/data/1045810/${accession.replaceAll('-', '')}/`,
});

export const nvdaFilings = {
  symbol: 'NVDA',
  cik: 1045810,
  source: 'sec',
  fetched_at: '2026-11-26T01:00:00Z',
  filings: [
    filing('0001045810-26-000090', '8-K', '2026-11-23', ['5.02', '9.01']),
    filing('0001045810-26-000088', '8-K', '2026-11-17', ['2.02', '9.01']),
    filing('0001045810-26-000075', '10-Q', '2026-08-26'),
  ],
};

/** NVIDIA valuation at a $180 close, shaped as the API returns it. */
export const nvdaValuation = {
  symbol: 'NVDA',
  name: 'NVIDIA CORP',
  currency: 'USD',
  price: '180.0000',
  price_date: '2026-11-25',
  shares: {
    reported: reported('24100000000', 'EntityCommonStockSharesOutstanding'),
    date: '2026-08-21',
    split_adjusted: '24100000000',
  },
  base_cash_flow: { value: '127006000000', basis: 'ttm', end: '2026-07-26' },
  net_cash: {
    value: '-10923000000',
    end: '2026-07-26',
    cash: reported('22443000000', 'CashAndCashEquivalentsAtCarryingValue'),
    debt: reported('33366000000', 'LongTermDebt'),
  },
  assumptions: {
    growth: '20',
    high_growth_years: 5,
    fade_years: 5,
    discount_rate: '9',
    terminal_growth: '2.5',
  },
  defaults: {
    growth: '20',
    high_growth_years: 5,
    fade_years: 5,
    discount_rate: '9',
    terminal_growth: '2.5',
  },
  limits: {
    growth: { min: '-50', max: '100' },
    high_growth_years: { min: '1', max: '15' },
    fade_years: { min: '0', max: '15' },
    discount_rate: { min: '1', max: '30' },
    terminal_growth: { min: '-5', max: '5' },
  },
  dcf: {
    per_share: '217.78',
    upside: '20.99',
    enterprise_value: '5259406279822',
    equity_value: '5248483279822',
    terminal_value: '7805292738719',
    terminal_present_value: '3297040003819',
    years: [],
  },
  unavailable: null,
  scenarios: [
    { name: 'bear', growth: '15', per_share: '166.26', upside: '-7.63' },
    { name: 'base', growth: '20', per_share: '217.78', upside: '20.99' },
    { name: 'bull', growth: '25', per_share: '283.55', upside: '57.53' },
  ],
  sensitivity: {
    discount_rates: ['7', '8', '9', '10', '11'],
    terminal_growths: ['1.5', '2.0', '2.5', '3.0', '3.5'],
    per_share: [
      ['277.13', '229.35', '194.55', '168.13', '147.44'],
      ['300.15', '244.70', '205.34', '176.02', '153.38'],
      ['328.29', '262.83', '217.78', '184.95', '160.02'],
      ['363.45', '284.59', '232.29', '195.15', '167.48'],
      ['408.66', '311.18', '249.44', '206.93', '175.94'],
    ],
  },
  reverse_dcf: {
    implied_growth: '16.12',
    revenue_cagr_3y: '100.05',
    revenue_cagr_5y: '66.9',
    fcf_cagr_3y: null,
  },
  relative: {
    pe: {
      current: '22.49',
      median: '47.75',
      low: '37.98',
      high: '51.27',
      implied_per_share: '382.15',
    },
    price_to_fcf: {
      current: '34.16',
      median: '56.47',
      low: '47.17',
      high: '57.19',
      implied_per_share: '297.6',
    },
    years: [
      {
        fiscal_year: 2024,
        end: '2024-01-28',
        price: '610.3100',
        market_cap: '1525775000000',
        pe: '51.27',
        price_to_fcf: '56.47',
      },
      {
        fiscal_year: 2025,
        end: '2025-01-26',
        price: '142.6200',
        market_cap: '3479928000000',
        pe: '47.75',
        price_to_fcf: '57.19',
      },
      {
        fiscal_year: 2026,
        end: '2026-01-25',
        price: '187.6700',
        market_cap: '4560381000000',
        pe: '37.98',
        price_to_fcf: '47.17',
      },
    ],
  },
  source: 'sec',
  fetched_at: '2026-11-26T01:00:00Z',
  computed_at: '2026-11-26T01:00:05Z',
};

const band = (day: number, p5: string, p25: string, p50: string, p75: string, p95: string) => ({
  day,
  p5,
  p25,
  p50,
  p75,
  p95,
});

/** A 7-day GARCH forecast for NVIDIA at a $152.55 close, shaped as the API returns it. */
export const nvdaForecast = {
  symbol: 'NVDA',
  model: 'garch',
  used_model: 'garch',
  fallback: null,
  horizon: 7,
  paths: 10000,
  seed: 4823019348120934,
  price: '152.5500',
  data_from: '2021-11-30',
  data_as_of: '2026-11-30',
  statistics: {
    observations: 1254,
    mean_daily_return: '0.1232',
    annual_volatility: '53.33',
    rolling_volatility_21d: '124.78',
    rolling_volatility_63d: '75.42',
    skewness: '0.55',
    excess_kurtosis: '6.61',
    max_drawdown: '65.61',
    current_drawdown: '36.24',
    outliers: 4,
    gaps: 0,
  },
  parameters: {
    mu: 0.001874,
    sigma: 0.033595,
    omega: 0.00002,
    alpha: 0.059071,
    beta: 0.924426,
    nu: 5.846988,
    persistence: 0.983497,
    half_life: 41.653108,
    long_run_volatility: 0.552152,
    last_variance: 0.005279,
    log_likelihood: 2597.232289,
    observations: 1254,
  },
  quantiles: { p5: '120.1000', p25: '141.2000', p50: '153.9000', p75: '167.3000', p95: '190.4000' },
  bands: [
    band(1, '141.0000', '148.9000', '152.7000', '156.5000', '163.9000'),
    band(2, '136.5000', '146.9000', '152.9000', '158.8000', '169.4000'),
    band(3, '132.8000', '145.4000', '153.1000', '160.7000', '174.0000'),
    band(4, '129.6000', '144.1000', '153.3000', '162.5000', '178.2000'),
    band(5, '126.6000', '143.0000', '153.5000', '164.2000', '182.3000'),
    band(6, '123.3000', '142.1000', '153.7000', '165.8000', '186.4000'),
    band(7, '120.1000', '141.2000', '153.9000', '167.3000', '190.4000'),
  ],
  expected_return: '1.12',
  volatility: '98.40',
  probability_of_loss: '47.66',
  downside_probability: '17.92',
  var: '21.27',
  cvar: '27.85',
  max_drawdown: { p50: '7.14', p95: '24.36' },
  target: null,
  validated: false,
  source: 'tiingo',
  created_at: '2026-11-30T23:10:00Z',
};

const metrics = (crps: string, coverage: string, direction: string | null) => ({
  count: 60,
  mae: '9.80',
  rmse: '12.40',
  crps,
  brier: '0.2410',
  coverage_50: '48.33',
  coverage_90: coverage,
  directional_accuracy: direction,
});

const horizonResult = (horizon: number, validated: string[]) => ({
  horizon,
  selected: 'gbm',
  models: [
    ['random_walk', '6.90', '88.33', null],
    ['gbm', '6.70', '90.00', '56.67'],
    ['bootstrap', '6.80', '86.67', '55.00'],
    ['garch', '7.10', '81.67', '53.33'],
  ].map(([model, crps, coverage, direction]) => ({
    model,
    validation: metrics(crps as string, coverage as string, direction),
    test: metrics(crps as string, coverage as string, direction),
    validated: validated.includes(model as string),
  })),
});

export const nvdaBacktest = {
  symbol: 'NVDA',
  status: 'complete',
  run: {
    version: '1',
    seed: 1234567890123,
    paths: 2000,
    step: 21,
    data_from: '2011-11-30',
    data_as_of: '2026-11-25',
    first_origin: '2016-11-28',
    split_on: '2021-11-24',
    last_origin: '2026-11-13',
    origins: 120,
    fallbacks: 0,
    horizons: [
      horizonResult(7, ['random_walk', 'gbm']),
      horizonResult(30, ['random_walk', 'gbm', 'bootstrap']),
      horizonResult(90, []),
      horizonResult(180, []),
    ],
    started_at: '2026-11-26T01:00:00Z',
    finished_at: '2026-11-26T01:00:40Z',
  },
  current: true,
  live: [],
  source: 'tiingo',
};

const strategy = (name: string, final: string, total: string, trades: number) => ({
  strategy: name,
  final_value: final,
  contributed: '10000.00',
  invested: '10000.00',
  trades,
  costs: `${(trades * 3.05).toFixed(2)}`,
  total_return: total,
  annual_return: '31.95',
  max_drawdown: '66.34',
  sharpe: '0.98',
  sortino: '1.41',
  cvar: '5.12',
});

export const nvdaStrategies = {
  symbol: 'NVDA',
  currency: 'USD',
  years: 5,
  mode: 'staged',
  months: 12,
  monthly: null,
  contributed: '10000.00',
  tranche: '20.00',
  fee: '3',
  slippage: '0.05',
  dip: '10',
  data_from: '2021-11-26',
  data_as_of: '2026-11-25',
  strategies: [
    strategy('buy_and_hold', '40021.50', '300.22', 1),
    strategy('dca', '35110.40', '251.10', 12),
    strategy('dip_buying', '38900.00', '289.00', 5),
  ],
  source: 'tiingo',
};

type Handler = (init: { method: string; body: unknown }) => { status?: number; body?: unknown };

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
    const result =
      typeof route === 'function' ? (route as Handler)({ method, body }) : { body: route };
    const status = result.status ?? 200;
    return {
      ok: status < 400,
      status,
      json: async () => result.body ?? null,
    } as Response;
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

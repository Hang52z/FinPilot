import type { TranslationKey } from '@/i18n';
import type { Source, ToolCall } from '@/services/agent';

const CHAT_ERRORS: Record<string, TranslationKey> = {
  llm_not_configured: 'agent.errors.notConfigured',
  llm_unavailable: 'agent.errors.unavailable',
  ai_budget_exceeded: 'agent.errors.budget',
  conversation_not_found: 'agent.errors.notFound',
  network: 'errors.serverUnreachable',
};

/** Why an answer could not be written. */
export const chatErrorKey = (code: string): TranslationKey => CHAT_ERRORS[code] ?? 'errors.generic';

const TOOL_ERRORS: Record<string, TranslationKey> = {
  symbol_not_found: 'agent.toolErrors.notFound',
  invalid_symbol: 'agent.toolErrors.notFound',
  company_not_found: 'agent.toolErrors.notFound',
  provider_unavailable: 'errors.dataUnavailable',
  provider_not_configured: 'errors.dataUnavailable',
  provider_quota_exceeded: 'errors.quotaExceeded',
  insufficient_history: 'agent.toolErrors.insufficientHistory',
  invalid_arguments: 'agent.toolErrors.invalid',
  unknown_tool: 'agent.toolErrors.invalid',
};

export const toolErrorKey = (code: string): TranslationKey => TOOL_ERRORS[code] ?? 'errors.generic';

const TOOLS: Record<string, TranslationKey> = {
  get_stock_quote: 'agent.tools.quote',
  get_stock_history: 'agent.tools.history',
  get_company_financials: 'agent.tools.financials',
  get_company_filings: 'agent.tools.filings',
  get_valuation: 'agent.tools.valuation',
  get_price_forecast: 'agent.tools.forecast',
  get_model_performance: 'agent.tools.performance',
  get_portfolio: 'agent.tools.portfolio',
  simulate_position_strategy: 'agent.tools.scenario',
};

export const toolKey = (name: string): TranslationKey => TOOLS[name] ?? 'agent.tools.other';

const SOURCE_TOOLS = new Set(Object.values(TOOLS).map((key) => key.split('.').at(-1)));

/** A source names the kind of data (`quote`, `forecast`, ...), the last part of a tool's key. */
export const sourceToolKey = (tool: string): TranslationKey =>
  SOURCE_TOOLS.has(tool) ? (`agent.tools.${tool}` as TranslationKey) : 'agent.tools.other';

const SOURCE_NAMES: Record<string, string> = { tiingo: 'Tiingo', sec: 'SEC EDGAR' };

/** `portfolio` is the user's own records; everything else is a data provider. */
export const sourceLabel = (source: string, portfolio: string) =>
  source === 'portfolio' ? portfolio : (SOURCE_NAMES[source] ?? source);

/** The distinct sources of an answer, in the order the tools were called. */
export function answerSources(tools: ToolCall[]): Source[] {
  const seen = new Set<string>();
  const out: Source[] = [];
  for (const source of tools.flatMap((t) => t.sources)) {
    const key = `${source.source}|${source.symbol}|${source.as_of}`;
    if (!seen.has(key)) {
      seen.add(key);
      out.push(source);
    }
  }
  return out;
}

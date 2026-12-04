import { apiDelete, apiGet, apiStream, type StreamEvent } from './api';
import type { Band } from './forecast';

export type Language = 'en' | 'zh';

export type Source = {
  tool: string;
  /** tiingo, sec or portfolio */
  source: string;
  symbol: string | null;
  as_of: string | null;
};

export type QuoteCard = {
  type: 'quote';
  symbol: string;
  name: string;
  currency: string;
  close: string;
  date: string;
  change_pct: string | null;
};

export type ValuationCard = {
  type: 'valuation';
  symbol: string;
  currency: string;
  price: string | null;
  dcf_value_per_share: string | null;
  implied_growth_pct: string | null;
};

export type ForecastCard = {
  type: 'forecast';
  symbol: string;
  horizon: number;
  price: string;
  bands: Band[];
  validated: boolean;
  model: string;
  data_as_of: string;
};

export type PortfolioCard = {
  type: 'portfolio';
  base_currency: string;
  total_value: string | null;
  unrealized_gain_pct: string | null;
  holdings: number;
};

export type Card = QuoteCard | ValuationCard | ForecastCard | PortfolioCard;

export type ToolCall = {
  name: string;
  arguments: Record<string, unknown>;
  /** Machine code when the tool failed. */
  error: string | null;
  card: Card | null;
  sources: Source[];
};

export type Message = {
  id: number;
  role: 'user' | 'assistant';
  content: string;
  status: 'complete' | 'stopped' | 'failed';
  error: string | null;
  tools: ToolCall[];
  /** Numbers in the answer that no tool result contains. */
  unsupported: string[];
  model: string | null;
  input_tokens: number;
  output_tokens: number;
  cost: string;
  created_at: string;
};

export type ConversationSummary = { id: number; title: string; updated_at: string };

export type Conversation = ConversationSummary & { messages: Message[] };

export type UsagePeriod = {
  answers: number;
  input_tokens: number;
  output_tokens: number;
  /** US dollars */
  cost: string;
};

export type Usage = {
  model: string | null;
  month: UsagePeriod;
  total: UsagePeriod;
  monthly_token_budget: number | null;
  input_price: string;
  output_price: string;
};

/** What the answer stream sends, in order: `start`, then `tool`/`tool_result`/`delta`, `done`. */
export type ChatEvent =
  | { event: 'start'; data: { conversation_id: number; question: Message | null } }
  | { event: 'tool'; data: { name: string } }
  | { event: 'tool_result'; data: ToolCall }
  | { event: 'delta'; data: { text: string } }
  | { event: 'done'; data: Message }
  | { event: 'error'; data: { error: string } };

export const getConversations = () =>
  apiGet<{ conversations: ConversationSummary[] }>('/agent/conversations');

export const getConversation = (id: number) => apiGet<Conversation>(`/agent/conversations/${id}`);

export const deleteConversation = (id: number) => apiDelete(`/agent/conversations/${id}`);

export const getUsage = () => apiGet<Usage>('/agent/usage');

type Body = { conversation_id: number | null; request_id: string; message: string };

export function streamChat(
  body: Body & { language: Language },
  onEvent: (event: ChatEvent) => void,
  signal: AbortSignal,
) {
  return apiStream('/agent/chat', body, onEvent as (e: StreamEvent) => void, signal);
}

export function streamRetry(
  conversationId: number,
  language: Language,
  onEvent: (event: ChatEvent) => void,
  signal: AbortSignal,
) {
  const path = `/agent/conversations/${conversationId}/retry`;
  return apiStream(path, { language }, onEvent as (e: StreamEvent) => void, signal);
}

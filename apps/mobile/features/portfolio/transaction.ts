import { errorKey } from '@/features/market/format';
import type { TranslationKey } from '@/i18n';
import { ApiError } from '@/services/api';
import type { Kind, Transaction, TransactionBody } from '@/services/portfolio';

export type Draft = {
  kind: Kind;
  date: string;
  symbol: string;
  quantity: string;
  price: string;
  fee: string;
  amount: string;
  fxRate: string;
};
export type DraftField = Exclude<keyof Draft, 'kind'>;
export type DraftErrors = Partial<Record<DraftField, TranslationKey>>;

export const isTrade = (kind: Kind) => kind === 'buy' || kind === 'sell';

/** The API's formats: decimals allowed per field. */
const NUMBER: Record<'quantity' | 'price' | 'fee' | 'amount' | 'fxRate', RegExp> = {
  quantity: /^\d+(\.\d{1,8})?$/,
  price: /^\d+(\.\d{1,6})?$/,
  fee: /^\d+(\.\d{1,2})?$/,
  amount: /^\d+(\.\d{1,2})?$/,
  fxRate: /^\d+(\.\d{1,8})?$/,
};
const SYMBOL = /^[A-Za-z][A-Za-z0-9.-]{0,9}$/;
const DATE = /^\d{4}-\d{2}-\d{2}$/;

/** Market dates follow New York, where US trades are dated. */
export function todayInNewYork(now: Date = new Date()): string {
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: 'America/New_York',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(now);
}

/** A key for one new transaction: a retried save records it once. */
export function newRequestId(): string {
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
}

export function emptyDraft(today: string): Draft {
  return {
    kind: 'buy',
    date: today,
    symbol: '',
    quantity: '',
    price: '',
    fee: '',
    amount: '',
    fxRate: '',
  };
}

export function draftFrom(t: Transaction, base: string): Draft {
  return {
    kind: t.kind,
    date: t.trade_date,
    symbol: t.symbol ?? '',
    quantity: t.quantity ?? '',
    price: t.price ?? '',
    fee: t.fee && Number(t.fee) !== 0 ? t.fee : '',
    amount: t.amount ?? '',
    fxRate: isTrade(t.kind) && t.currency !== base ? t.fx_rate : '',
  };
}

function validDate(text: string, today: string): boolean {
  if (!DATE.test(text) || text > today || text < '1970-01-01') return false;
  const parsed = new Date(`${text}T00:00:00Z`);
  return !Number.isNaN(parsed.getTime()) && parsed.toISOString().startsWith(text);
}

/** Checks the draft as the API will; `needsFx` when the security's currency is not the base. */
export function validateTransaction(
  draft: Draft,
  needsFx: boolean,
  today: string,
): { body: TransactionBody | null; errors: DraftErrors } {
  const errors: DraftErrors = {};
  const text = (field: DraftField) => draft[field].trim();
  const positive = (field: keyof typeof NUMBER, optional = false) => {
    const value = text(field);
    if (optional && value === '') return;
    if (!NUMBER[field].test(value)) errors[field] = 'transaction.errors.number';
    else if (!optional && Number(value) <= 0) errors[field] = 'transaction.errors.positive';
  };

  if (!validDate(text('date'), today)) errors.date = 'transaction.errors.date';
  if (isTrade(draft.kind)) {
    if (!SYMBOL.test(text('symbol'))) errors.symbol = 'transaction.errors.symbol';
    positive('quantity');
    positive('price');
    positive('fee', true);
    if (needsFx) positive('fxRate');
  } else {
    positive('amount');
  }
  if (Object.keys(errors).length > 0) return { body: null, errors };

  const body: TransactionBody = isTrade(draft.kind)
    ? {
        kind: draft.kind,
        trade_date: text('date'),
        symbol: text('symbol').toUpperCase(),
        quantity: text('quantity'),
        price: text('price'),
        fee: text('fee') || '0',
        ...(needsFx ? { fx_rate: text('fxRate') } : {}),
      }
    : { kind: draft.kind, trade_date: text('date'), amount: text('amount') };
  return { body, errors };
}

const SAVE_ERRORS: Record<string, TranslationKey> = {
  insufficient_shares: 'transaction.errors.insufficientShares',
  fx_rate_required: 'transaction.errors.fxRequired',
  invalid_date: 'transaction.errors.date',
  transaction_not_found: 'transaction.errors.notFound',
};

export function saveErrorKey(error: unknown): TranslationKey {
  return (error instanceof ApiError && SAVE_ERRORS[error.code]) || errorKey(error);
}

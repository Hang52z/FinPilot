import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import {
  createTransaction,
  deleteTransaction,
  getPortfolio,
  getScenario,
  getTransactions,
  setBaseCurrency,
  setFxRate,
  updateTransaction,
  type ScenarioBody,
  type TransactionBody,
} from '@/services/portfolio';

const PORTFOLIO = ['portfolio'] as const;

export function usePortfolio(enabled = true) {
  return useQuery({ queryKey: PORTFOLIO, queryFn: getPortfolio, enabled });
}

export function useTransactions() {
  return useQuery({ queryKey: [...PORTFOLIO, 'transactions'], queryFn: getTransactions });
}

/** Every change reloads the holdings and transactions derived from it. */
function usePortfolioMutation<V>(fn: (vars: V) => Promise<unknown>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => client.invalidateQueries({ queryKey: PORTFOLIO }),
  });
}

export const useSaveTransaction = () =>
  usePortfolioMutation(
    ({ id, body, requestId }: { id?: number; body: TransactionBody; requestId: string }) =>
      id === undefined ? createTransaction(body, requestId) : updateTransaction(id, body),
  );

export const useDeleteTransaction = () => usePortfolioMutation(deleteTransaction);

export const useBaseCurrency = () => usePortfolioMutation(setBaseCurrency);

export const useFxRate = () =>
  usePortfolioMutation(
    ({ currency, rate, asOf }: { currency: string; rate: string; asOf: string }) =>
      setFxRate(currency, rate, asOf),
  );

/** Stateless calculation: the same inputs always give the same result. */
export function useScenario(body: ScenarioBody | null) {
  return useQuery({
    queryKey: ['scenario', body],
    queryFn: () => getScenario(body as ScenarioBody),
    enabled: body !== null,
    staleTime: Infinity,
    placeholderData: keepPreviousData,
  });
}

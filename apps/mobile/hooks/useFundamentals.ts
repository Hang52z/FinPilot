import { useQuery } from '@tanstack/react-query';

import { getFilings, getFundamentals, type PeriodKind } from '@/services/fundamentals';

/** Filings arrive a few times a quarter; the API checks SEC at most every six hours. */
const HOURLY = 60 * 60 * 1000;

/**
 * `enabled` waits for the stock request: valuation ratios use the daily close it stores.
 */
export function useFundamentals(symbol: string, period: PeriodKind, enabled: boolean) {
  return useQuery({
    queryKey: ['fundamentals', symbol, period],
    queryFn: () => getFundamentals(symbol, period),
    enabled,
    staleTime: HOURLY,
    placeholderData: (previous) => previous,
  });
}

export function useFilings(symbol: string, enabled: boolean) {
  return useQuery({
    queryKey: ['filings', symbol],
    queryFn: () => getFilings(symbol),
    enabled,
    staleTime: HOURLY,
  });
}

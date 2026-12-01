import { useQuery } from '@tanstack/react-query';

import { getForecast, type Horizon, type Model } from '@/services/forecast';

/**
 * A forecast is stored per day of data, so it changes only with a new close.
 * `enabled` waits for the stock request, which stores the closes the model is fitted to.
 */
export function useForecast(
  symbol: string,
  params: { model: Model; horizon: Horizon; target: string | null },
  enabled: boolean,
) {
  return useQuery({
    queryKey: ['forecast', symbol, params],
    queryFn: () => getForecast(symbol, params),
    enabled,
    staleTime: 60 * 60 * 1000,
    placeholderData: (previous, query) => (query?.queryKey[1] === symbol ? previous : undefined),
  });
}

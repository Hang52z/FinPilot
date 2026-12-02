import { useQuery } from '@tanstack/react-query';

import {
  getStrategies,
  type Assumptions,
  type Mode,
  type Period,
  type StagedMonths,
} from '@/services/strategies';

type Params = { years: Period; mode: Mode; months: StagedMonths; assumptions: Assumptions };

/** Strategy results change only with a new close or other assumptions. */
export function useStrategies(symbol: string, params: Params, enabled: boolean) {
  const { years, mode, months, assumptions } = params;
  return useQuery({
    queryKey: ['strategies', symbol, params],
    queryFn: () => getStrategies(symbol, years, mode, months, assumptions),
    enabled,
    staleTime: 60 * 60 * 1000,
    placeholderData: (previous, query) => (query?.queryKey[1] === symbol ? previous : undefined),
  });
}

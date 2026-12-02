import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef } from 'react';

import { getBacktest, startBacktest } from '@/services/forecast';

const POLL_MS = 3000;

/** The latest backtest; polls while one is running, then refreshes forecasts (`validated`). */
export function useBacktest(symbol: string, enabled: boolean) {
  const client = useQueryClient();
  const key = ['backtest', symbol];
  const query = useQuery({
    queryKey: key,
    queryFn: () => getBacktest(symbol),
    enabled,
    refetchInterval: (q) => (q.state.data?.status === 'running' ? POLL_MS : false),
  });
  const start = useMutation({
    mutationFn: () => startBacktest(symbol),
    onSuccess: (data) => client.setQueryData(key, data),
  });

  const status = query.data?.status;
  const previous = useRef(status);
  useEffect(() => {
    if (previous.current === 'running' && status === 'complete') {
      void client.invalidateQueries({ queryKey: ['forecast', symbol] });
    }
    previous.current = status;
  }, [client, status, symbol]);

  return { query, start };
}

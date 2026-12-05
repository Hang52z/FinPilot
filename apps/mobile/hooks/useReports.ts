import { useQuery } from '@tanstack/react-query';

import { getLatestReport, getReport } from '@/services/reports';

/** A new report appears once per trading day. */
export function useLatestReport() {
  return useQuery({
    queryKey: ['reports', 'latest'],
    queryFn: getLatestReport,
    retry: false, // 404 until the first report exists
    staleTime: 15 * 60 * 1000,
  });
}

export function useReport(date: string) {
  return useQuery({ queryKey: ['reports', date], queryFn: () => getReport(date) });
}

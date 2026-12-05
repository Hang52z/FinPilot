import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { createAlert, deleteAlert, getAlerts, setAlertEnabled } from '@/services/alerts';

const ALERTS = ['alerts'] as const;

export function useAlerts() {
  return useQuery({ queryKey: ALERTS, queryFn: getAlerts });
}

function useAlertMutation<V>(fn: (vars: V) => Promise<unknown>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => client.invalidateQueries({ queryKey: ALERTS }),
  });
}

export const useCreateAlert = () => useAlertMutation(createAlert);

export const useToggleAlert = () =>
  useAlertMutation(({ id, enabled }: { id: number; enabled: boolean }) =>
    setAlertEnabled(id, enabled),
  );

export const useDeleteAlert = () => useAlertMutation(deleteAlert);

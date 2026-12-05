import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import {
  getInbox,
  getNotificationSettings,
  markRead,
  saveNotificationSettings,
  type NotificationSettings,
} from '@/services/notifications';

const NOTIFICATIONS = ['notifications'] as const;
const SETTINGS = [...NOTIFICATIONS, 'settings'] as const;

/** New entries arrive from the daily job, so the inbox is checked every few minutes. */
export function useInbox() {
  return useQuery({
    queryKey: [...NOTIFICATIONS, 'inbox'],
    queryFn: getInbox,
    refetchInterval: 5 * 60 * 1000,
  });
}

export function useMarkRead() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: markRead,
    onSuccess: () => client.invalidateQueries({ queryKey: [...NOTIFICATIONS, 'inbox'] }),
  });
}

export function useNotificationSettings() {
  return useQuery({ queryKey: SETTINGS, queryFn: getNotificationSettings });
}

/** Saves the whole settings; the screen shows the change at once and rolls back on failure. */
export function useSaveNotificationSettings() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: saveNotificationSettings,
    onMutate: async (next: NotificationSettings) => {
      await client.cancelQueries({ queryKey: SETTINGS });
      const previous = client.getQueryData<NotificationSettings>(SETTINGS);
      client.setQueryData(SETTINGS, next);
      return { previous };
    },
    onError: (_error, _next, context) => client.setQueryData(SETTINGS, context?.previous),
    onSuccess: (saved) => client.setQueryData(SETTINGS, saved),
  });
}

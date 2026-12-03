import { useSyncExternalStore } from 'react';

import { getSession, subscribe } from '@/services/session';

/** The current session; `undefined` until it has been read from storage. */
export function useSession() {
  return useSyncExternalStore(subscribe, getSession, getSession);
}

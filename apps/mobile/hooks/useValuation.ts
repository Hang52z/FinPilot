import AsyncStorage from '@react-native-async-storage/async-storage';
import { useQuery } from '@tanstack/react-query';
import { useCallback, useEffect, useRef, useState } from 'react';

import { getPeers, getValuation, type Assumptions } from '@/services/valuation';

const HOURLY = 60 * 60 * 1000;
export const MAX_PEERS = 5;

/**
 * `assumptions` null uses the API's defaults. While new assumptions load, the previous result for
 * the same symbol stays on screen. `enabled` waits for the stock request, which stores the close.
 */
export function useValuation(symbol: string, assumptions: Assumptions | null, enabled: boolean) {
  return useQuery({
    queryKey: ['valuation', symbol, assumptions],
    queryFn: () => getValuation(symbol, assumptions),
    enabled,
    staleTime: HOURLY,
    placeholderData: (previous, query) => (query?.queryKey[1] === symbol ? previous : undefined),
  });
}

export function usePeers(symbol: string, peers: string[]) {
  return useQuery({
    queryKey: ['peers', symbol, peers],
    queryFn: () => getPeers(symbol, peers),
    enabled: peers.length > 0,
    staleTime: HOURLY,
    placeholderData: (previous, query) => (query?.queryKey[1] === symbol ? previous : undefined),
  });
}

const storageKey = (symbol: string) => `peers:${symbol}`;

/** Peer symbols chosen for a company, remembered on this device. */
export function usePeerList(symbol: string) {
  const [peers, setPeers] = useState<string[]>([]);
  // The list as of the last change, so quick successive edits never overwrite each other.
  const current = useRef<string[]>([]);

  useEffect(() => {
    let active = true;
    current.current = [];
    setPeers([]);
    AsyncStorage.getItem(storageKey(symbol))
      .then((saved) => {
        const list: unknown = saved ? JSON.parse(saved) : [];
        if (active && Array.isArray(list)) {
          current.current = list.map(String).slice(0, MAX_PEERS);
          setPeers(current.current);
        }
      })
      .catch(() => undefined); // nothing saved, or unreadable: start empty
    return () => {
      active = false;
    };
  }, [symbol]);

  const save = useCallback(
    (next: string[]) => {
      current.current = next;
      setPeers(next);
      void AsyncStorage.setItem(storageKey(symbol), JSON.stringify(next));
    },
    [symbol],
  );

  return {
    peers,
    add: (peer: string) => {
      const list = current.current;
      if (peer !== symbol && !list.includes(peer) && list.length < MAX_PEERS) save([...list, peer]);
    },
    remove: (peer: string) => save(current.current.filter((p) => p !== peer)),
  };
}

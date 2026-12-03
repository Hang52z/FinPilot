import AsyncStorage from '@react-native-async-storage/async-storage';

/**
 * The signed-in session: a token kept in memory for requests and in AsyncStorage across launches
 * (localStorage on the web). `null` means signed out; `undefined` means not loaded yet.
 */
export type Session = { username: string; token: string } | null;

const STORAGE_KEY = 'finpilot.session';
let current: Session | undefined;
const listeners = new Set<() => void>();

function emit() {
  listeners.forEach((listener) => listener());
}

export function getSession(): Session | undefined {
  return current;
}

export function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** Reads the saved session once; a session set in this run is not replaced. */
export async function loadSession(): Promise<void> {
  if (current !== undefined) return;
  try {
    const saved = await AsyncStorage.getItem(STORAGE_KEY);
    current ??= saved ? (JSON.parse(saved) as Session) : null;
  } catch {
    current ??= null; // unreadable storage: sign in again
  }
  emit();
}

export async function setSession(session: Session): Promise<void> {
  current = session;
  emit();
  try {
    if (session) await AsyncStorage.setItem(STORAGE_KEY, JSON.stringify(session));
    else await AsyncStorage.removeItem(STORAGE_KEY);
  } catch {
    // Storage failure is non-fatal: the session still holds until the app closes.
  }
}

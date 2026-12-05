import AsyncStorage from '@react-native-async-storage/async-storage';
import * as SecureStore from 'expo-secure-store';
import { Platform } from 'react-native';

/**
 * The signed-in user. The access token lives in memory only and lasts minutes. The refresh token
 * that renews it is in the device keychain on iOS and Android, and in an HttpOnly cookie on the
 * web, where no script can read it. The username is remembered so the app opens signed in.
 *
 * `null` means signed out; `undefined` means not loaded yet.
 */
export type Session = { username: string } | null;

/** What the server answers to sign-in, sign-up and refresh. */
export type Issued = {
  username: string;
  access_token: string;
  expires_at: string;
  refresh_token: string | null; // the phone app's; null on the web or when unchanged
};

const USER_KEY = 'finpilot.user';
const REFRESH_KEY = 'finpilot.refresh';
const OLD_KEY = 'finpilot.session'; // the single-account version's token, no longer accepted
const WEB = Platform.OS === 'web'; // the web keeps the refresh token in a cookie instead

let current: Session | undefined;
let accessToken: string | null = null;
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

export const getAccessToken = () => accessToken;

export async function getRefreshToken(): Promise<string | null> {
  if (WEB) return null;
  try {
    return await SecureStore.getItemAsync(REFRESH_KEY);
  } catch {
    return null;
  }
}

/** Reads the saved user once; a session set in this run is not replaced. */
export async function loadSession(): Promise<void> {
  if (current !== undefined) return;
  let saved: Session = null;
  try {
    await AsyncStorage.removeItem(OLD_KEY);
    const username = await AsyncStorage.getItem(USER_KEY);
    // On a phone, a session needs its refresh token; on the web the cookie is checked on use.
    if (username && (WEB || (await getRefreshToken()))) saved = { username };
  } catch {
    saved = null; // unreadable storage: sign in again
  }
  current ??= saved;
  emit();
}

/** Sign-in, sign-up or a refresh succeeded. */
export async function startSession(issued: Issued): Promise<void> {
  accessToken = issued.access_token;
  const changed = current?.username !== issued.username;
  current = { username: issued.username };
  if (changed) emit();
  try {
    if (issued.refresh_token && !WEB)
      await SecureStore.setItemAsync(REFRESH_KEY, issued.refresh_token);
    await AsyncStorage.setItem(USER_KEY, issued.username);
  } catch {
    // Storage failure is non-fatal: the session still holds until the app closes.
  }
}

export async function endSession(): Promise<void> {
  accessToken = null;
  current = null;
  emit();
  try {
    await AsyncStorage.removeItem(USER_KEY);
    if (!WEB) await SecureStore.deleteItemAsync(REFRESH_KEY);
  } catch {
    // Nothing more to do: the session is gone from memory.
  }
}

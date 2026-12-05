import { apiGet, apiPost, CLIENT, request } from './api';
import { endSession, startSession, type Issued } from './session';

/** Mirrors the server's rules (auth/service.py); the server checks them again. */
export const USERNAME = /^[A-Za-z0-9_.-]{3,30}$/;
export const MIN_PASSWORD = 10;

export async function signIn(username: string, password: string): Promise<void> {
  await startSession(await apiPost<Issued>('/auth/login', { username, password, client: CLIENT }));
}

export async function signUp(username: string, password: string): Promise<void> {
  await startSession(
    await apiPost<Issued>('/auth/register', { username, password, client: CLIENT }),
  );
}

/** Ends the session on the server too; signs out here even when the server cannot be reached. */
export async function signOut(): Promise<void> {
  try {
    await apiPost<null>('/auth/logout', {});
  } catch {
    // Offline or already ended: forgetting the tokens here is what matters.
  }
  await endSession();
}

export const registrationOpen = () => apiGet<{ open: boolean }>('/auth/registration');

/** Other devices are signed out; this one stays signed in. */
export const changePassword = (current: string, next: string) =>
  apiPost<null>('/auth/password', { current_password: current, new_password: next });

/** Everything the account owns, as the server's JSON export. */
export const exportData = () => apiGet<Record<string, unknown>>('/account/export');

export async function deleteAccount(password: string): Promise<void> {
  await request<null>('DELETE', '/account', { password });
  await endSession();
}

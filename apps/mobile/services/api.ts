import { fetch as streamingFetch } from 'expo/fetch';
import { Platform } from 'react-native';

import {
  endSession,
  getAccessToken,
  getRefreshToken,
  getSession,
  startSession,
  type Issued,
} from './session';

const BASE_URL = process.env.EXPO_PUBLIC_API_URL ?? 'http://localhost:8000';
const API = `${BASE_URL}/api/v1`;

/** A failed request. `code` is the backend's machine code (`{"error": "<code>"}`), or `network`. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
  ) {
    super(`API request failed: ${status} ${code}`);
  }
}

function headers(token: string | null, accept: string, json: boolean) {
  return {
    Accept: accept,
    ...(json ? { 'Content-Type': 'application/json' } : {}),
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  };
}

function failure(status: number, data: unknown): ApiError {
  const code = data && typeof data === 'object' && 'error' in data ? String(data.error) : 'unknown';
  return new ApiError(status, code);
}

/** `web` sessions keep their refresh token in a cookie; `app` sessions in the keychain. */
export const CLIENT = Platform.OS === 'web' ? 'web' : 'app';

/** Requests to /auth carry the refresh cookie on the web (in development the API is another port). */
const withCookie = { credentials: 'include' } as const;

let renewing: Promise<boolean> | null = null;

/**
 * Get a new access token with the refresh token. True when renewed; false (and signed out) when
 * the server refused it. A network failure keeps the session: the next request tries again.
 * Concurrent callers share one refresh, so a rotated refresh token is never sent twice.
 */
export function renewSession(): Promise<boolean> {
  renewing ??= (async () => {
    try {
      const refresh = await getRefreshToken();
      let response: Response;
      try {
        response = await fetch(`${API}/auth/refresh`, {
          method: 'POST',
          headers: headers(null, 'application/json', true),
          body: JSON.stringify(refresh ? { refresh_token: refresh } : {}),
          ...withCookie,
        });
      } catch {
        throw new ApiError(0, 'network');
      }
      if (response.status === 401) {
        await endSession();
        return false;
      }
      const data: unknown = await response.json().catch(() => null);
      if (!response.ok) throw failure(response.status, data);
      await startSession(data as Issued);
      return true;
    } finally {
      renewing = null;
    }
  })();
  return renewing;
}

/**
 * Send with the access token, getting one first when there is none. A `401 unauthorized` renews
 * the token once and repeats the request; when the session cannot be renewed it ends, which shows
 * the sign-in screen.
 */
async function authorized(send: (token: string | null) => Promise<Response>): Promise<Response> {
  const signedIn = Boolean(getSession());
  if (signedIn && !getAccessToken() && !(await renewSession()))
    throw new ApiError(401, 'unauthorized');
  let response: Response;
  try {
    response = await send(getAccessToken());
  } catch {
    throw new ApiError(0, 'network');
  }
  if (response.status !== 401 || !signedIn) return response;
  const error = failure(401, await response.json().catch(() => null));
  if (error.code !== 'unauthorized') throw error; // e.g. a wrong current password
  if (!(await renewSession())) throw error;
  try {
    return await send(getAccessToken());
  } catch {
    throw new ApiError(0, 'network');
  }
}

export async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await authorized((token) =>
    fetch(`${API}${path}`, {
      method,
      headers: headers(token, 'application/json', body !== undefined),
      body: body === undefined ? undefined : JSON.stringify(body),
      ...(path.startsWith('/auth/') ? withCookie : {}),
    }),
  );
  const data: unknown = response.status === 204 ? null : await response.json().catch(() => null);
  if (!response.ok) throw failure(response.status, data);
  return data as T;
}

export type StreamEvent = { event: string; data: unknown };

/** Complete server-sent events at the start of `buffer`, and the incomplete rest. */
export function parseEvents(buffer: string): { events: StreamEvent[]; rest: string } {
  const blocks = buffer.replaceAll('\r\n', '\n').split('\n\n');
  const rest = blocks.pop() ?? '';
  const events: StreamEvent[] = [];
  for (const block of blocks) {
    let event = 'message';
    const data: string[] = [];
    for (const line of block.split('\n')) {
      if (line.startsWith('event:')) event = line.slice(6).trim();
      else if (line.startsWith('data:')) data.push(line.slice(5).trimStart());
    }
    if (data.length) events.push({ event, data: JSON.parse(data.join('\n')) });
  }
  return { events, rest };
}

/**
 * POST and read the server-sent events of the response as they arrive. Aborting `signal` stops
 * reading and closes the connection (`ApiError` code `aborted`).
 */
export async function apiStream(
  path: string,
  body: unknown,
  onEvent: (event: StreamEvent) => void,
  signal: AbortSignal,
): Promise<void> {
  try {
    const response = await authorized(
      (token) =>
        streamingFetch(`${API}${path}`, {
          method: 'POST',
          headers: headers(token, 'text/event-stream', true),
          body: JSON.stringify(body),
          signal,
        }) as unknown as Promise<Response>,
    );
    if (!response.ok) throw failure(response.status, await response.json().catch(() => null));
    const reader = response.body!.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const parsed = parseEvents(buffer);
      buffer = parsed.rest;
      parsed.events.forEach(onEvent);
    }
  } catch (error) {
    if (signal.aborted) throw new ApiError(0, 'aborted');
    if (error instanceof ApiError) throw error;
    throw new ApiError(0, 'network');
  }
}

/** Client-chosen id that makes a submission safe to resend: the server stores it once. */
export function newRequestId(): string {
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
}

export const apiGet = <T>(path: string) => request<T>('GET', path);
export const apiPost = <T>(path: string, body: unknown) => request<T>('POST', path, body);
export const apiPut = <T>(path: string, body: unknown) => request<T>('PUT', path, body);
export const apiPatch = (path: string, body: unknown) => request<null>('PATCH', path, body);
export const apiDelete = (path: string) => request<null>('DELETE', path);

export type Health = {
  status: 'ok' | 'degraded';
  database: 'ok' | 'unavailable';
  version: string;
};

export const getHealth = () => apiGet<Health>('/health');

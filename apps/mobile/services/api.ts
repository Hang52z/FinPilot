import { fetch as streamingFetch } from 'expo/fetch';

import { getSession, setSession } from './session';

const BASE_URL = process.env.EXPO_PUBLIC_API_URL ?? 'http://localhost:8000';

/** A failed request. `code` is the backend's machine code (`{"error": "<code>"}`), or `network`. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
  ) {
    super(`API request failed: ${status} ${code}`);
  }
}

function headers(token: string | undefined, accept: string, json: boolean) {
  return {
    Accept: accept,
    ...(json ? { 'Content-Type': 'application/json' } : {}),
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  };
}

function failure(status: number, data: unknown, token: string | undefined): ApiError {
  const code = data && typeof data === 'object' && 'error' in data ? String(data.error) : 'unknown';
  // An expired or revoked token: sign out, which shows the sign-in screen.
  if (code === 'unauthorized' && token) void setSession(null);
  return new ApiError(status, code);
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const token = getSession()?.token;
  let response: Response;
  try {
    response = await fetch(`${BASE_URL}/api/v1${path}`, {
      method,
      headers: headers(token, 'application/json', body !== undefined),
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, 'network');
  }
  const data: unknown = response.status === 204 ? null : await response.json().catch(() => null);
  if (!response.ok) throw failure(response.status, data, token);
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
  const token = getSession()?.token;
  try {
    const response = await streamingFetch(`${BASE_URL}/api/v1${path}`, {
      method: 'POST',
      headers: headers(token, 'text/event-stream', true),
      body: JSON.stringify(body),
      signal,
    });
    if (!response.ok)
      throw failure(response.status, await response.json().catch(() => null), token);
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

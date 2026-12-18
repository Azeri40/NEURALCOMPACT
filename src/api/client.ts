/**
 * Thin fetch wrapper for the CompactAI API gateway.
 * In development Vite proxies /api to the gateway on :8080 (see vite.config.ts);
 * set VITE_API_URL to point somewhere else.
 */
const BASE = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, '') ?? '';
const TOKEN_KEY = 'compactai.token';
export const OFFLINE_MESSAGE = 'The CompactAI server is offline right now, so accounts and the leaderboard are unavailable. The Physics Lab still works.';
const CLIENT_KEY = 'compactai.client';

/** Anonymous, per-browser id: it owns Fizi conversations for visitors who are not signed in. */
export function clientId(): string {
  let id = localStorage.getItem(CLIENT_KEY);
  if (!id || !/^[A-Za-z0-9-]{16,64}$/.test(id)) {
    id = (crypto.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}-${Math.random().toString(36).slice(2)}`).replace(/[^A-Za-z0-9-]/g, '');
    localStorage.setItem(CLIENT_KEY, id);
  }
  return id;
}

export const apiBase = BASE;

/** Headers every API call carries (auth token, anonymous Fizi client id). */
export function authHeaders(): Record<string, string> {
  const token = tokenStore.get();
  return { 'X-Fizi-Client': clientId(), ...(token ? { Authorization: `Bearer ${token}` } : {}) };
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly fields: Record<string, string> = {},
    readonly code: string | null = null,
  ) {
    super(message);
  }

  /** The gateway or a service is not running (network error or 502/503/504). */
  get offline() {
    return this.status === 0 || this.status === 502 || this.status === 503 || this.status === 504;
  }
}

export const tokenStore = {
  get: () => localStorage.getItem(TOKEN_KEY),
  set: (token: string) => localStorage.setItem(TOKEN_KEY, token),
  clear: () => localStorage.removeItem(TOKEN_KEY),
};

export async function api<T>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const { json, headers, ...rest } = init;
  let res: Response;
  try {
    res = await fetch(BASE + path, {
      ...rest,
      headers: {
        Accept: 'application/json',
        ...(json !== undefined && { 'Content-Type': 'application/json' }),
        ...authHeaders(),
        ...headers,
      },
      body: json !== undefined ? JSON.stringify(json) : rest.body,
    });
  } catch {
    throw new ApiError(OFFLINE_MESSAGE, 0);
  }

  if (res.status === 204) return undefined as T;
  const isJson = res.headers.get('content-type')?.includes('json') ?? false;
  const body = isJson ? await res.json().catch(() => null) : null;
  // A non-JSON answer means no API is behind this origin (e.g. a static host such as GitHub Pages).
  if (!isJson) throw new ApiError(OFFLINE_MESSAGE, 0);
  if (!res.ok) {
    const offline = res.status === 502 || res.status === 503 || res.status === 504;
    // Two error shapes: {message, fields} (accounts) and {error: {code, message}} (research API).
    const err = body?.error && typeof body.error === 'object' ? body.error : null;
    const message = err?.message ?? body?.message ?? (offline ? OFFLINE_MESSAGE : `Request failed (${res.status})`);
    throw new ApiError(message, res.status, body?.fields ?? {}, err?.code ?? null);
  }
  return body as T;
}

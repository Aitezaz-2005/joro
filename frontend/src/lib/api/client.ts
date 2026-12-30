import { ApiError, apiErrorFromEnvelope, parseErrorEnvelope } from "./errors";

export type RequestOptions = {
  method?: string;
  body?: unknown;
  token?: string;
  signal?: AbortSignal;
  timeoutMs?: number;
};

export type ApiClientOptions = {
  baseUrl: string;
  fetch?: typeof fetch;
  defaultTimeoutMs?: number;
};

export type ApiClient = {
  request<T>(path: string, o?: RequestOptions): Promise<T>;
};

export const DEFAULT_TIMEOUT_MS = 10_000;

function networkError(): ApiError {
  return new ApiError({ status: 0, code: "network_error", message: "Network request failed." });
}

function unexpected(status: number): ApiError {
  return new ApiError({
    status,
    code: "unexpected_response",
    message: "The server returned an unexpected response.",
  });
}

export function createApiClient(opts: ApiClientOptions): ApiClient {
  const base = opts.baseUrl.replace(/\/+$/, "");
  const defaultTimeout = opts.defaultTimeoutMs ?? DEFAULT_TIMEOUT_MS;

  async function request<T>(path: string, o: RequestOptions = {}): Promise<T> {
    const doFetch = opts.fetch ?? globalThis.fetch.bind(globalThis);
    const headers: Record<string, string> = { Accept: "application/json" };
    const hasBody = o.body !== undefined;
    if (hasBody) headers["Content-Type"] = "application/json";
    if (o.token) headers["Authorization"] = `Bearer ${o.token}`;

    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), o.timeoutMs ?? defaultTimeout);
    const onCallerAbort = () => controller.abort();
    if (o.signal) {
      if (o.signal.aborted) controller.abort();
      else o.signal.addEventListener("abort", onCallerAbort, { once: true });
    }

    try {
      let response: Response;
      let text: string;
      try {
        response = await doFetch(`${base}${path.startsWith("/") ? path : `/${path}`}`, {
          method: o.method ?? "GET",
          headers,
          body: hasBody ? JSON.stringify(o.body) : undefined,
          credentials: "omit",
          signal: controller.signal,
        });
        text = await response.text();
      } catch {
        throw networkError();
      }

      let json: unknown;
      let isJson = true;
      try {
        json = JSON.parse(text);
      } catch {
        isJson = false;
      }

      if (!response.ok) {
        const env = isJson ? parseErrorEnvelope(json) : null;
        throw env ? apiErrorFromEnvelope(response.status, env) : unexpected(response.status);
      }
      if (!isJson) throw unexpected(response.status);
      return json as T;
    } finally {
      clearTimeout(timer);
      o.signal?.removeEventListener("abort", onCallerAbort);
    }
  }

  return { request };
}

/** Thrown on HTTP 429. `retryAfterSeconds` comes from the Retry-After header, or null if absent or invalid. */
export class RateLimitedError extends ApiError {
  readonly retryAfterSeconds: number | null;

  constructor(init: ConstructorParameters<typeof ApiError>[0], retryAfterSeconds: number | null) {
    super(init);
    this.name = "RateLimitedError";
    this.retryAfterSeconds = retryAfterSeconds;
  }
}

export const API_PREFIX = "/api/v1";

export type ApiFetchOptions = {
  method?: string;
  body?: unknown;
  signal?: AbortSignal;
  timeoutMs?: number;
};

/** Overridable collaborators. Defaults load the real auth client and env lazily, so importing this module needs no env. */
export type ApiFetchDeps = {
  apiBase: () => Promise<string>;
  getToken: () => Promise<string | null>;
  refresh: () => Promise<string | null>;
  signOut: () => Promise<void>;
  fetch?: typeof fetch;
};

const defaultDeps: ApiFetchDeps = {
  apiBase: async () => {
    const { env } = await import("@/lib/env");
    return `${env.VITE_API_BASE_URL.replace(/\/+$/, "")}${API_PREFIX}`;
  },
  getToken: async () => {
    const { getSession } = await import("@/lib/auth/auth-client");
    const result = await getSession();
    return result.ok ? (result.data?.access_token ?? null) : null;
  },
  refresh: async () => {
    const { refreshSession } = await import("@/lib/auth/auth-client");
    const result = await refreshSession();
    return result.ok ? (result.data?.access_token ?? null) : null;
  },
  signOut: async () => {
    const { signOut } = await import("@/lib/auth/auth-client");
    await signOut();
  },
};

let deps: ApiFetchDeps = defaultDeps;
let refreshInFlight: Promise<string | null> | null = null;

/** Test hook: replaces the collaborators. Call with no argument to restore the defaults. */
export function configureApiFetch(next?: Partial<ApiFetchDeps>): void {
  deps = next ? { ...defaultDeps, ...next } : defaultDeps;
  refreshInFlight = null;
}

/** True only when `url` has the same origin as `apiBase` and its path is under the /api/v1 prefix. */
export function isApiUrl(url: string, apiBase: string): boolean {
  try {
    const target = new URL(url);
    const base = new URL(apiBase);
    return (
      target.origin === base.origin &&
      (target.pathname === API_PREFIX || target.pathname.startsWith(`${API_PREFIX}/`))
    );
  } catch {
    return false;
  }
}

function sharedRefresh(): Promise<string | null> {
  refreshInFlight ??= deps
    .refresh()
    .catch(() => null)
    .finally(() => {
      refreshInFlight = null;
    });
  return refreshInFlight;
}

function parseRetryAfter(value: string | null): number | null {
  if (value === null || !/^\d+$/.test(value.trim())) return null;
  return Number.parseInt(value.trim(), 10);
}

async function attempt(
  url: string,
  apiBase: string,
  token: string | null,
  o: ApiFetchOptions,
): Promise<{ response: Response; text: string }> {
  const doFetch = deps.fetch ?? globalThis.fetch.bind(globalThis);
  const headers: Record<string, string> = { Accept: "application/json" };
  const hasBody = o.body !== undefined;
  if (hasBody) headers["Content-Type"] = "application/json";
  if (token && isApiUrl(url, apiBase)) headers["Authorization"] = `Bearer ${token}`;

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), o.timeoutMs ?? DEFAULT_TIMEOUT_MS);
  const onCallerAbort = () => controller.abort();
  if (o.signal) {
    if (o.signal.aborted) controller.abort();
    else o.signal.addEventListener("abort", onCallerAbort, { once: true });
  }
  try {
    const response = await doFetch(url, {
      method: o.method ?? "GET",
      headers,
      body: hasBody ? JSON.stringify(o.body) : undefined,
      credentials: "omit",
      signal: controller.signal,
    });
    return { response, text: await response.text() };
  } catch {
    throw networkError();
  } finally {
    clearTimeout(timer);
    o.signal?.removeEventListener("abort", onCallerAbort);
  }
}

/**
 * Like `apiFetch`, for a non-JSON success body (the registrations CSV export). Errors still
 * arrive as the JSON error envelope and throw `ApiError`.
 */
export async function apiFetchText(path: string, o: ApiFetchOptions = {}): Promise<string> {
  const apiBase = await deps.apiBase();
  const url = `${apiBase}${path.startsWith("/") ? path : `/${path}`}`;
  let token = await deps.getToken();
  let result = await attempt(url, apiBase, token, o);
  if (result.response.status === 401 && token) {
    token = await sharedRefresh();
    if (token) result = await attempt(url, apiBase, token, o);
    if (!token || result.response.status === 401) await deps.signOut();
  }
  const { response, text } = result;
  if (response.ok) return text;
  let envelope = null;
  try {
    envelope = parseErrorEnvelope(JSON.parse(text));
  } catch {
    envelope = null;
  }
  throw envelope ? apiErrorFromEnvelope(response.status, envelope) : unexpected(response.status);
}

/**
 * Calls the API at `${VITE_API_BASE_URL}/api/v1${path}` with the session's bearer token.
 * On 401 it refreshes once (shared across concurrent calls), retries once, then signs out.
 * On 403 `account_disabled` it signs out. On 429 it throws RateLimitedError.
 */
export async function apiFetch<T>(path: string, o: ApiFetchOptions = {}): Promise<T> {
  const apiBase = await deps.apiBase();
  const url = `${apiBase}${path.startsWith("/") ? path : `/${path}`}`;

  let token = await deps.getToken();
  let result = await attempt(url, apiBase, token, o);

  if (result.response.status === 401 && token) {
    token = await sharedRefresh();
    if (token) result = await attempt(url, apiBase, token, o);
    if (!token || result.response.status === 401) {
      await deps.signOut();
    }
  }

  const { response, text } = result;
  let json: unknown;
  let isJson = true;
  try {
    json = JSON.parse(text);
  } catch {
    isJson = false;
  }

  if (!response.ok) {
    const envelope = isJson ? parseErrorEnvelope(json) : null;
    const error = envelope
      ? apiErrorFromEnvelope(response.status, envelope)
      : unexpected(response.status);
    if (response.status === 403 && error.code === "account_disabled") {
      await deps.signOut();
    }
    if (response.status === 429) {
      throw new RateLimitedError(
        {
          status: 429,
          code: error.code,
          message: error.message,
          request_id: error.request_id,
          details: error.details,
        },
        parseRetryAfter(response.headers.get("Retry-After")),
      );
    }
    throw error;
  }
  if (!isJson) throw unexpected(response.status);
  return json as T;
}

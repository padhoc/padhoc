/**
 * Small typed client for the Padhoc API.
 *
 * - Always sends `Content-Type: application/json` on mutating requests (the API's CSRF rule).
 * - Maps the `{ error: { code, message, details } }` envelope to `ApiError`.
 * - On 401 redirects to `/login` and remembers the intended URL.
 */

export const API_BASE = "/api/v1";

export interface ApiProblem {
  code?: string;
  message: string;
  hint?: string;
  loc?: (string | number)[];
  type?: string;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: unknown;

  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }

  /** `details.problems` as a list, when present (query_rejected, invalid_request, ...). */
  get problems(): ApiProblem[] {
    const d = this.details as { problems?: unknown } | null | undefined;
    if (d && Array.isArray(d.problems)) {
      return d.problems.filter((p): p is ApiProblem => typeof p === "object" && p !== null && "message" in p);
    }
    return [];
  }
}

export function isApiError(err: unknown): err is ApiError {
  return err instanceof ApiError;
}

export function errorMessage(err: unknown): string {
  if (isApiError(err)) return err.message;
  if (err instanceof Error) return err.message;
  return String(err);
}

type Method = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

export interface RequestOptions {
  method?: Method;
  body?: unknown;
  query?: Record<string, string | number | boolean | null | undefined>;
  /** Skip the automatic redirect to /login on 401 (used by the auth bootstrap itself). */
  noRedirect?: boolean;
  signal?: AbortSignal;
}

const LOGIN_PATH = "/login";
export const RETURN_TO_KEY = "padhoc:returnTo";

function rememberIntendedUrl(): void {
  const here = window.location.pathname + window.location.search;
  if (!here.startsWith(LOGIN_PATH) && !here.startsWith("/setup")) {
    try {
      sessionStorage.setItem(RETURN_TO_KEY, here);
    } catch {
      /* storage may be unavailable */
    }
  }
}

/** Where the person was going, left in place: a sign-in link carries it to another tab or phone. */
export function peekIntendedUrl(): string | null {
  try {
    return sessionStorage.getItem(RETURN_TO_KEY);
  } catch {
    return null;
  }
}

export function takeIntendedUrl(): string | null {
  try {
    const value = sessionStorage.getItem(RETURN_TO_KEY);
    sessionStorage.removeItem(RETURN_TO_KEY);
    return value;
  } catch {
    return null;
  }
}

function buildUrl(path: string, query?: RequestOptions["query"]): string {
  const url = path.startsWith("/api/") ? path : `${API_BASE}${path}`;
  if (!query) return url;
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null || value === "") continue;
    params.set(key, String(value));
  }
  const qs = params.toString();
  return qs ? `${url}?${qs}` : url;
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const method = options.method ?? "GET";
  const headers: Record<string, string> = { Accept: "application/json" };
  let body: string | undefined;
  if (method !== "GET") {
    // The API rejects cookie-authenticated mutations without a JSON content type (CSRF rule).
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.body ?? {});
  }

  let response: Response;
  try {
    response = await fetch(buildUrl(path, options.query), {
      method,
      headers,
      body,
      credentials: "same-origin",
      signal: options.signal,
    });
  } catch (err) {
    throw new ApiError(0, "network", err instanceof Error ? err.message : "network error");
  }

  if (response.status === 401 && !options.noRedirect) {
    rememberIntendedUrl();
    if (!window.location.pathname.startsWith(LOGIN_PATH)) {
      window.location.assign(LOGIN_PATH);
    }
  }

  const text = await response.text();
  let payload: unknown = null;
  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = null;
    }
  }

  if (!response.ok) {
    const envelope = payload as { error?: { code?: string; message?: string; details?: unknown } } | null;
    const err = envelope?.error;
    throw new ApiError(
      response.status,
      err?.code ?? `http_${response.status}`,
      err?.message ?? (text || response.statusText || "request failed"),
      err?.details,
    );
  }
  return payload as T;
}

export const api = {
  get: <T>(
    path: string,
    query?: RequestOptions["query"],
    options?: Omit<RequestOptions, "method" | "query">,
  ) => request<T>(path, { ...options, method: "GET", query }),
  post: <T>(path: string, body?: unknown, options?: Omit<RequestOptions, "method" | "body">) =>
    request<T>(path, { ...options, method: "POST", body }),
  put: <T>(path: string, body?: unknown) => request<T>(path, { method: "PUT", body }),
  patch: <T>(path: string, body?: unknown) => request<T>(path, { method: "PATCH", body }),
  delete: <T>(path: string, body?: unknown) => request<T>(path, { method: "DELETE", body }),
};

export function wsPath(workspaceId: string, path = ""): string {
  return `/workspaces/${workspaceId}${path}`;
}

/**
 * Minimal fetch wrapper for the KavuSalama API.
 *
 * - Same-origin requests (`/api/v1/...`), so the HttpOnly session cookie is sent
 *   automatically; the session token is never readable by JavaScript.
 * - State-changing requests echo the readable `ks_csrf` cookie in `X-CSRF-Token`
 *   (double-submit CSRF protection enforced by the backend).
 */

export const API_BASE = "/api/v1";
const CSRF_COOKIE = "ks_csrf";
const CSRF_HEADER = "X-CSRF-Token";

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details?: unknown,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/** The request never reached the server (offline, DNS, connection refused, timeout). */
export class NetworkError extends Error {
  constructor(message = "Network unavailable") {
    super(message);
    this.name = "NetworkError";
  }
}

export function readCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie.split("; ").find((c) => c.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.split("=").slice(1).join("=")) : null;
}

export function isNetworkError(e: unknown): e is NetworkError {
  return e instanceof NetworkError;
}

type Options = Omit<RequestInit, "body"> & { body?: unknown; timeoutMs?: number };

export async function apiFetch<T>(path: string, options: Options = {}): Promise<T> {
  const { body, timeoutMs = 20000, headers, ...rest } = options;
  const method = (rest.method ?? "GET").toUpperCase();
  const h = new Headers(headers);
  if (body !== undefined) h.set("Content-Type", "application/json");
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    const token = readCookie(CSRF_COOKIE);
    if (token) h.set(CSRF_HEADER, token);
  }
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      ...rest,
      method,
      headers: h,
      credentials: "same-origin",
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: rest.signal ?? controller.signal,
    });
  } catch {
    throw new NetworkError();
  } finally {
    clearTimeout(timer);
  }
  // A gateway error while the API is unreachable behaves like being offline.
  if (res.status === 502 || res.status === 503 || res.status === 504) {
    throw new NetworkError(`Server unreachable (${res.status})`);
  }
  if (!res.ok) {
    let code = `http_${res.status}`;
    let message = res.statusText || "Request failed";
    let details: unknown;
    try {
      const data = await res.json();
      if (data?.error) {
        code = data.error.code ?? code;
        message = data.error.message ?? message;
        details = data.error.details;
      }
    } catch {
      /* non-JSON error */
    }
    throw new ApiError(res.status, code, message, details);
  }
  if (res.status === 204) return undefined as T;
  const type = res.headers.get("content-type") ?? "";
  return (type.includes("application/json") ? res.json() : res.text()) as Promise<T>;
}

export const api = {
  get: <T>(path: string, init?: Options) => apiFetch<T>(path, { ...init, method: "GET" }),
  post: <T>(path: string, body?: unknown) => apiFetch<T>(path, { method: "POST", body }),
  patch: <T>(path: string, body?: unknown) => apiFetch<T>(path, { method: "PATCH", body }),
  delete: <T>(path: string) => apiFetch<T>(path, { method: "DELETE" }),
};

export function qs(params: Record<string, string | number | boolean | null | undefined>) {
  const s = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") s.set(k, String(v));
  }
  const str = s.toString();
  return str ? `?${str}` : "";
}

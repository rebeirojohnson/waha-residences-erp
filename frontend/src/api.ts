export type ApiErrorBody = { detail?: string; [key: string]: unknown };

export class ApiError extends Error {
  status: number;
  body: ApiErrorBody;

  constructor(status: number, body: ApiErrorBody) {
    super(typeof body.detail === "string" ? body.detail : "Request failed");
    this.status = status;
    this.body = body;
  }
}

let csrfToken = "";

export async function bootstrapCsrf() {
  const response = await fetch("/api/auth/csrf/", { credentials: "same-origin" });
  if (!response.ok) throw new Error("Could not initialize a secure session.");
  const data = (await response.json()) as { csrfToken: string };
  csrfToken = data.csrfToken;
  return csrfToken;
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method ?? "GET").toUpperCase();
  if (!["GET", "HEAD", "OPTIONS"].includes(method) && (!csrfToken || path === '/api/auth/login/')) await bootstrapCsrf();
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) headers.set("X-CSRFToken", csrfToken);
  const response = await fetch(path, { ...init, headers, credentials: "same-origin", cache:'no-store', signal:init.signal ?? AbortSignal.timeout(60000) });
  if (response.status === 204) {
    if (path === '/api/auth/logout/') csrfToken = '';
    return undefined as T;
  }
  const body = (await response.json().catch(() => ({}))) as ApiErrorBody;
  if (!response.ok) {
    if(response.status === 403){
      csrfToken = '';
      window.dispatchEvent(new Event('session-check'));
      if(!body.detail) body.detail = 'Session check failed. Refresh and try again.';
    }
    throw new ApiError(response.status, body);
  }
  if (typeof body.csrfToken === 'string') csrfToken = body.csrfToken;
  return body as T;
}

export const json = (method: string, value?: unknown): RequestInit => ({
  method,
  body: value === undefined ? undefined : JSON.stringify(value),
});

export type Page<T> = { count: number; next: string | null; previous: string | null; results: T[] };

export function queryString(values: Record<string, string | number | undefined | null>) {
  const params = new URLSearchParams();
  Object.entries(values).forEach(([key, value]) => {
    if (value !== undefined && value !== null && String(value).trim()) params.set(key, String(value));
  });
  const text = params.toString();
  return text ? `?${text}` : "";
}

export const money = (value: string | number | undefined) =>
  new Intl.NumberFormat("en-AE", { style: "currency", currency: "AED", minimumFractionDigits: 0, maximumFractionDigits: 2 }).format(
    Number(value ?? 0),
  );

export const shortDate = (value?: string | null) =>
  value ? new Intl.DateTimeFormat("en-AE", { timeZone:'Asia/Dubai', day: "2-digit", month: "short", year: "numeric" }).format(new Date(value)) : "—";

export const today = () => new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Dubai'}).format(new Date());
export const thisMonth = () => today().slice(0,7);

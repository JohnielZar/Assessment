/** Thin fetch wrapper: cookie session, CSRF header on unsafe methods, typed errors. */

export const CSRF_COOKIE = "assessify_csrf";

export class ApiError extends Error {
  status: number;
  detail: unknown;
  fieldErrors: Record<string, string>;

  constructor(status: number, message: string, detail?: unknown, fieldErrors: Record<string, string> = {}) {
    super(message);
    this.status = status;
    this.detail = detail;
    this.fieldErrors = fieldErrors;
  }
}

export function readCookie(name: string): string | null {
  const match = document.cookie.split("; ").find((c) => c.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.slice(name.length + 1)) : null;
}

type Query = Record<string, string | number | boolean | null | undefined>;

export function buildUrl(path: string, query?: Query): string {
  const url = path.startsWith("/api") ? path : `/api${path}`;
  if (!query) return url;
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) {
    if (v !== undefined && v !== null && v !== "") params.set(k, String(v));
  }
  const qs = params.toString();
  return qs ? `${url}?${qs}` : url;
}

let unauthorizedHandler: (() => void) | null = null;
export function onUnauthorized(handler: () => void) {
  unauthorizedHandler = handler;
}

function messageFrom(status: number, body: any): { message: string; fields: Record<string, string> } {
  const fields: Record<string, string> = {};
  if (body && Array.isArray(body.errors)) {
    for (const e of body.errors) if (e?.field) fields[e.field] = e.message;
  }
  const detail = body?.detail;
  if (typeof detail === "string") return { message: detail, fields };
  if (detail && typeof detail === "object" && typeof detail.message === "string") return { message: detail.message, fields };
  if (status === 0) return { message: "Cannot reach the server. Check your connection.", fields };
  if (status === 413) return { message: "The file is too large.", fields };
  if (status === 429) return { message: "Too many requests. Please wait a moment.", fields };
  if (status >= 500) return { message: "Something went wrong on the server. Please try again.", fields };
  return { message: `Request failed (${status}).`, fields };
}

export async function request<T>(method: string, path: string, opts: { body?: unknown; query?: Query; form?: FormData; signal?: AbortSignal } = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    const csrf = readCookie(CSRF_COOKIE);
    if (csrf) headers["X-CSRF-Token"] = csrf;
  }
  let body: BodyInit | undefined;
  if (opts.form) body = opts.form;
  else if (opts.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.body);
  }
  let res: Response;
  try {
    res = await fetch(buildUrl(path, opts.query), { method, headers, body, credentials: "same-origin", signal: opts.signal });
  } catch (err) {
    if ((err as Error).name === "AbortError") throw err;
    throw new ApiError(0, messageFrom(0, null).message);
  }
  const text = await res.text();
  let data: any = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }
  if (!res.ok) {
    if (res.status === 401 && unauthorizedHandler && !path.includes("/auth/login")) unauthorizedHandler();
    const { message, fields } = messageFrom(res.status, data);
    throw new ApiError(res.status, message, data?.detail ?? data, fields);
  }
  return data as T;
}

export const api = {
  get: <T>(path: string, query?: Query, signal?: AbortSignal) => request<T>("GET", path, { query, signal }),
  post: <T>(path: string, body?: unknown, query?: Query) => request<T>("POST", path, { body, query }),
  put: <T>(path: string, body?: unknown, query?: Query) => request<T>("PUT", path, { body, query }),
  del: <T>(path: string, query?: Query) => request<T>("DELETE", path, { query }),
  upload: <T>(path: string, form: FormData, query?: Query) => request<T>("POST", path, { form, query }),
};

/** Download a binary export (PDF/XLSX/CSV) using the session cookie and save it with the server's file name. */
export async function download(path: string, query?: Query, fallbackName = "download"): Promise<void> {
  const res = await fetch(buildUrl(path, query), { credentials: "same-origin" });
  if (!res.ok) {
    let data: any = null;
    try {
      data = await res.json();
    } catch {
      /* not JSON */
    }
    throw new ApiError(res.status, messageFrom(res.status, data).message, data?.detail);
  }
  const blob = await res.blob();
  const disposition = res.headers.get("content-disposition") ?? "";
  const name = /filename="?([^";]+)"?/.exec(disposition)?.[1] ?? fallbackName;
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function errorMessage(err: unknown): string {
  if (err instanceof ApiError) return err.message;
  if (err instanceof Error) return err.message;
  return "Unexpected error.";
}

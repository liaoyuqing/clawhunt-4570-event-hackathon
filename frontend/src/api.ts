const BASE = import.meta.env.VITE_API_BASE ?? "";

export class ApiError extends Error {
  status: number;
  detail: any;
  constructor(status: number, detail: any) {
    super(detail?.message ?? (typeof detail === "string" ? detail : `请求失败（HTTP ${status}）`));
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

const ADMIN_HEADERS: Record<string, string> = { "X-Actor-Id": "evt-admin", "X-Role": "admin" };

async function parse<T>(res: Response): Promise<T> {
  const text = await res.text();
  const body = text ? JSON.parse(text) : null;
  if (!res.ok) throw new ApiError(res.status, body?.detail ?? body);
  return body as T;
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await fetch(`${BASE}/api/v1${path}`, {
    ...init,
    headers: { ...ADMIN_HEADERS, ...(init.headers ?? {}) },
  });
  return parse<T>(res);
}

export async function upload<T>(path: string, form: FormData): Promise<T> {
  const res = await fetch(`${BASE}/api/v1${path}`, { method: "POST", body: form, headers: ADMIN_HEADERS });
  return parse<T>(res);
}

export function jsonInit(method: string, body?: unknown): RequestInit {
  return {
    method,
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  };
}

export function errorText(error: unknown): string {
  if (error instanceof ApiError) {
    const detail = error.detail;
    if (detail?.code) return `${detail.message ?? detail.code}（${detail.code}）`;
    return error.message;
  }
  return error instanceof Error ? error.message : String(error);
}

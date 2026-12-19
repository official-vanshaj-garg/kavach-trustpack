import type {
  ApiErrorPayload,
  AskData,
  AuditData,
  AuthData,
  HealthData,
  ImportData,
  PackDocumentsData,
  PackSummary,
  SearchData,
} from "../types/api";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId: string | null;
  readonly checks?: ApiErrorPayload["checks"];

  constructor(
    status: number,
    code: string,
    message: string,
    requestId: string | null = null,
    checks?: ApiErrorPayload["checks"],
  ) {
    super(message);
    this.status = status;
    this.code = code;
    this.requestId = requestId;
    this.checks = checks;
  }
}

let csrfToken: string | null = null;

export function setCsrfToken(token: string | null): void {
  csrfToken = token;
}

async function requestJson<T>(
  path: string,
  options: {
    method?: "GET" | "POST";
    body?: BodyInit;
    isJson?: boolean;
    requireCsrf?: boolean;
  } = {},
): Promise<T> {
  const { method = "GET", body, isJson = true, requireCsrf = false } = options;
  const headers: Record<string, string> = {};
  if (isJson && body !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  if (requireCsrf && csrfToken) {
    headers["X-CSRF-Token"] = csrfToken;
  }

  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, {
      method,
      credentials: "include",
      headers,
      body,
    });
  } catch {
    throw new ApiError(0, "BACKEND_UNREACHABLE", "Local backend at 127.0.0.1:8000 is unreachable.");
  }

  if (response.status === 204) {
    return undefined as T;
  }

  let parsed: { request_id?: string; data?: T; error?: ApiErrorPayload } | null = null;
  try {
    parsed = await response.json();
  } catch {
    throw new ApiError(response.status, "INVALID_RESPONSE", "Unexpected non-JSON response from backend.");
  }

  if (!response.ok || parsed?.error) {
    const err = parsed?.error;
    throw new ApiError(
      response.status,
      err?.code ?? "HTTP_ERROR",
      err?.message ?? `Request failed (${response.status}).`,
      parsed?.request_id ?? null,
      err?.checks,
    );
  }

  return parsed?.data as T;
}

export const api = {
  health(): Promise<HealthData> {
    return requestJson<HealthData>("/health");
  },
  async login(username: string, password: string): Promise<AuthData> {
    const data = await requestJson<AuthData>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    });
    setCsrfToken(data.csrf_token);
    return data;
  },
  async me(): Promise<AuthData> {
    const data = await requestJson<AuthData>("/auth/me");
    setCsrfToken(data.csrf_token);
    return data;
  },
  async logout(): Promise<void> {
    await requestJson<void>("/auth/logout", {
      method: "POST",
      requireCsrf: true,
    });
    setCsrfToken(null);
  },
  listPacks(): Promise<{ packs: PackSummary[] }> {
    return requestJson<{ packs: PackSummary[] }>("/packs");
  },
  importPack(file: File): Promise<ImportData> {
    const form = new FormData();
    form.append("file", file);
    return requestJson<ImportData>("/packs/import", {
      method: "POST",
      body: form,
      isJson: false,
      requireCsrf: true,
    });
  },
  getPackDocuments(packId: number): Promise<PackDocumentsData> {
    return requestJson<PackDocumentsData>(`/packs/${packId}/documents`);
  },
  search(query: string, packId?: number): Promise<SearchData> {
    const payload: { query: string; pack_id?: number } = { query };
    if (packId !== undefined) {
      payload.pack_id = packId;
    }
    return requestJson<SearchData>("/search", {
      method: "POST",
      body: JSON.stringify(payload),
      requireCsrf: true,
    });
  },
  ask(question: string, packId?: number): Promise<AskData> {
    const payload: { question: string; pack_id?: number } = { question };
    if (packId !== undefined) {
      payload.pack_id = packId;
    }
    return requestJson<AskData>("/ask", {
      method: "POST",
      body: JSON.stringify(payload),
      requireCsrf: true,
    });
  },
  listAudit(limit = 50, beforeId?: number): Promise<AuditData> {
    const params = new URLSearchParams({ limit: String(limit) });
    if (beforeId !== undefined) {
      params.set("before_id", String(beforeId));
    }
    return requestJson<AuditData>(`/audit?${params.toString()}`);
  },
};

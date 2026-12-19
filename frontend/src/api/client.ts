import type { ApiErrorPayload } from "../types/api";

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

export class StaleSessionError extends Error {
  constructor() {
    super("Session changed while request was in flight.");
  }
}

let csrfToken: string | null = null;
let authEpoch = 0;
let unauthorizedHandler: (() => void) | null = null;

export function setCsrfToken(token: string | null): void {
  csrfToken = token;
}

export function getCsrfToken(): string | null {
  return csrfToken;
}

export function getAuthEpoch(): number {
  return authEpoch;
}

export function bumpAuthEpoch(): number {
  authEpoch += 1;
  csrfToken = null;
  return authEpoch;
}

export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler;
}

export interface RequestOptions {
  method?: "GET" | "POST";
  body?: BodyInit;
  isJson?: boolean;
  requireCsrf?: boolean;
  signal?: AbortSignal;
  timeoutMs?: number;
  notifyOn401?: boolean;
}

export async function requestJson<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const {
    method = "GET",
    body,
    isJson = true,
    requireCsrf = false,
    signal,
    timeoutMs = 15_000,
    notifyOn401 = true,
  } = options;

  const requestEpoch = authEpoch;
  const headers: Record<string, string> = {};
  if (isJson && body !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  if (requireCsrf && csrfToken) {
    headers["X-CSRF-Token"] = csrfToken;
  }

  const controller = new AbortController();
  let timedOut = false;
  let userAborted = false;

  const onExternalAbort = () => {
    userAborted = true;
    controller.abort();
  };
  if (signal) {
    if (signal.aborted) {
      throw new ApiError(0, "ABORTED", "Request cancelled.");
    }
    signal.addEventListener("abort", onExternalAbort, { once: true });
  }

  const timer = window.setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);

  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, {
      method,
      credentials: "include",
      headers,
      body,
      signal: controller.signal,
    });
  } catch {
    if (userAborted) {
      throw new ApiError(0, "ABORTED", "Request cancelled in the browser.");
    }
    if (timedOut) {
      throw new ApiError(
        0,
        "REQUEST_TIMEOUT",
        "Request timed out waiting for the local backend.",
      );
    }
    throw new ApiError(
      0,
      "BACKEND_UNREACHABLE",
      "Local backend at 127.0.0.1:8000 is unreachable.",
    );
  } finally {
    window.clearTimeout(timer);
    if (signal) {
      signal.removeEventListener("abort", onExternalAbort);
    }
  }

  if (requestEpoch !== authEpoch) {
    throw new StaleSessionError();
  }

  if (response.status === 204) {
    return undefined as T;
  }

  let parsed: { request_id?: string; data?: T; error?: ApiErrorPayload } | null = null;
  try {
    parsed = (await response.json()) as {
      request_id?: string;
      data?: T;
      error?: ApiErrorPayload;
    };
  } catch {
    throw new ApiError(
      response.status,
      "INVALID_RESPONSE",
      "Unexpected non-JSON response from backend.",
    );
  }

  if (requestEpoch !== authEpoch) {
    throw new StaleSessionError();
  }

  if (!response.ok || parsed?.error) {
    const err = parsed?.error;
    if (response.status === 401 && notifyOn401 && unauthorizedHandler) {
      bumpAuthEpoch();
      unauthorizedHandler();
    }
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

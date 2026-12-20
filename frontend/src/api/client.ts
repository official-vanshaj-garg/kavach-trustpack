import type { ApiErrorPayload } from "../types/api";
import { isChecksMap, isPlainRecord } from "./validators";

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
  allowEmpty204?: boolean;
  validateData?: (data: unknown) => boolean;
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
    allowEmpty204 = false,
    validateData,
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

  const abortPromise = new Promise<never>((_, reject) => {
    controller.signal.addEventListener(
      "abort",
      () => {
        if (userAborted) {
          reject(new ApiError(0, "ABORTED", "Request cancelled in the browser."));
        } else if (timedOut) {
          reject(
            new ApiError(
              0,
              "REQUEST_TIMEOUT",
              "Request timed out waiting for the local backend.",
            ),
          );
        } else {
          reject(new ApiError(0, "ABORTED", "Request aborted."));
        }
      },
      { once: true },
    );
  });

  let response: Response;
  let parsedUnknown: unknown;
  let invalidatedBy401 = false;

  try {
    try {
      response = await Promise.race([
        fetch(`/api/v1${path}`, {
          method,
          credentials: "include",
          headers,
          body,
          signal: controller.signal,
        }),
        abortPromise,
      ]);
    } catch (err) {
      if (err instanceof ApiError) {
        throw err;
      }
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
    }

    if (requestEpoch !== authEpoch) {
      throw new StaleSessionError();
    }

    // UI-R02: Invalidate current-epoch session on 401 regardless of body format.
    if (response.status === 401 && notifyOn401 && unauthorizedHandler) {
      invalidatedBy401 = true;
      bumpAuthEpoch();
      unauthorizedHandler();
    }

    if (response.status === 204) {
      if (!allowEmpty204) {
        throw new ApiError(
          204,
          "INVALID_RESPONSE",
          "Unexpected empty response from backend.",
        );
      }
      return undefined as T;
    }

    try {
      parsedUnknown = await Promise.race([response.json(), abortPromise]);
    } catch (err) {
      if (err instanceof ApiError) {
        throw err;
      }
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
        response.status,
        "INVALID_RESPONSE",
        "Unexpected non-JSON response from backend.",
      );
    }
  } finally {
    // UI-R01: Keep deadline & cancellation active through full body consumption.
    window.clearTimeout(timer);
    if (signal) {
      signal.removeEventListener("abort", onExternalAbort);
    }
  }

  if (!invalidatedBy401 && requestEpoch !== authEpoch) {
    throw new StaleSessionError();
  }

  if (!isPlainRecord(parsedUnknown) || typeof parsedUnknown.request_id !== "string") {
    throw new ApiError(
      response.status,
      "INVALID_RESPONSE",
      "Malformed response envelope from backend.",
    );
  }

  const requestId = parsedUnknown.request_id;
  const errObj = parsedUnknown.error;

  if (!response.ok || errObj !== undefined) {
    if (isPlainRecord(errObj) && typeof errObj.code === "string" && typeof errObj.message === "string") {
      if (errObj.checks !== undefined && !isChecksMap(errObj.checks)) {
        throw new ApiError(
          response.status,
          "INVALID_RESPONSE",
          "Malformed verification checks in error envelope.",
          requestId,
        );
      }
      throw new ApiError(
        response.status,
        errObj.code,
        errObj.message,
        requestId,
        errObj.checks as ApiErrorPayload["checks"],
      );
    }
    throw new ApiError(
      response.status,
      "HTTP_ERROR",
      `Request failed (${response.status}).`,
      requestId,
    );
  }

  if (!("data" in parsedUnknown) || parsedUnknown.data === undefined) {
    throw new ApiError(
      response.status,
      "INVALID_RESPONSE",
      "Missing data payload in backend response.",
      requestId,
    );
  }

  if (validateData && !validateData(parsedUnknown.data)) {
    throw new ApiError(
      response.status,
      "INVALID_RESPONSE",
      "Backend response data did not match the expected contract.",
      requestId,
    );
  }

  return parsedUnknown.data as T;
}

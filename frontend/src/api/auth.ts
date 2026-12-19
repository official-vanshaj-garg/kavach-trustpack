import type { AuthData, HealthData } from "../types/api";
import { ApiError, bumpAuthEpoch, requestJson, setCsrfToken } from "./client";

function isRecord(v: unknown): v is Record<string, unknown> {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

function isHealthData(v: unknown): boolean {
  return (
    isRecord(v) &&
    typeof v.app === "string" &&
    typeof v.db === "boolean" &&
    typeof v.cedar_ready === "boolean" &&
    typeof v.ai_ready === "boolean" &&
    typeof v.model === "string" &&
    typeof v.version === "string"
  );
}

function isAuthData(v: unknown): boolean {
  return (
    isRecord(v) &&
    isRecord(v.user) &&
    typeof v.user.id === "string" &&
    (v.user.role === "reader" || v.user.role === "reviewer") &&
    typeof v.csrf_token === "string"
  );
}

export function fetchHealth(signal?: AbortSignal): Promise<HealthData> {
  return requestJson<HealthData>("/health", {
    signal,
    notifyOn401: false,
    validateData: isHealthData,
  });
}

export async function login(username: string, password: string): Promise<AuthData> {
  const data = await requestJson<AuthData>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ username, password }),
    notifyOn401: false,
    validateData: isAuthData,
  });
  bumpAuthEpoch();
  setCsrfToken(data.csrf_token);
  return data;
}

export async function fetchMe(signal?: AbortSignal): Promise<AuthData> {
  const data = await requestJson<AuthData>("/auth/me", {
    signal,
    notifyOn401: false,
    validateData: isAuthData,
  });
  setCsrfToken(data.csrf_token);
  return data;
}

export async function logout(): Promise<void> {
  try {
    await requestJson<void>("/auth/logout", {
      method: "POST",
      requireCsrf: true,
      notifyOn401: false,
      allowEmpty204: true,
    });
    bumpAuthEpoch();
  } catch (err) {
    if (err instanceof ApiError && err.status === 401) {
      bumpAuthEpoch();
      return;
    }
    throw err;
  }
}

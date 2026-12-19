import type { AuthData, HealthData } from "../types/api";
import { ApiError, bumpAuthEpoch, requestJson, setCsrfToken } from "./client";

export function fetchHealth(signal?: AbortSignal): Promise<HealthData> {
  return requestJson<HealthData>("/health", { signal, notifyOn401: false });
}

export async function login(username: string, password: string): Promise<AuthData> {
  const data = await requestJson<AuthData>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ username, password }),
    notifyOn401: false,
  });
  bumpAuthEpoch();
  setCsrfToken(data.csrf_token);
  return data;
}

export async function fetchMe(signal?: AbortSignal): Promise<AuthData> {
  const data = await requestJson<AuthData>("/auth/me", {
    signal,
    notifyOn401: false,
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

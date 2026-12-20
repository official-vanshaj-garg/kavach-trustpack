import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fetchHealth, login, logout } from "../api/auth";
import {
  ApiError,
  StaleSessionError,
  bumpAuthEpoch,
  getCsrfToken,
  requestJson,
  setCsrfToken,
  setUnauthorizedHandler,
} from "../api/client";
import { searchEvidence } from "../api/search";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("API client and security boundaries", () => {
  beforeEach(() => {
    bumpAuthEpoch();
    localStorage.clear();
    sessionStorage.clear();
    setUnauthorizedHandler(null);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("parses success envelope and sends relative /api/v1 URLs", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      jsonResponse({
        request_id: "r1",
        data: { app: "KAVACH TrustPack", db: true, cedar_ready: true, ai_ready: false, model: "gemma4:e2b", version: "0.1.0" },
      }),
    );

    const data = await fetchHealth();
    expect(data.app).toBe("KAVACH TrustPack");
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/health",
      expect.objectContaining({ credentials: "include", method: "GET" }),
    );
  });

  it("attaches X-CSRF-Token on protected POSTs and keeps secrets out of web storage", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        jsonResponse({
          request_id: "r-login",
          data: { user: { id: "reader-01", role: "reader" }, csrf_token: "csrf-secret-xyz" },
        }),
      )
      .mockResolvedValueOnce(
        jsonResponse({
          request_id: "r-search",
          data: { hits: [] },
        }),
      );

    await login("demo-reader", "pw");
    expect(getCsrfToken()).toBe("csrf-secret-xyz");
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);

    await searchEvidence("cold wave");
    const [, init] = fetchMock.mock.calls[1];
    expect((init?.headers as Record<string, string>)["X-CSRF-Token"]).toBe("csrf-secret-xyz");
  });

  it("handles 204 logout, network failure, invalid JSON, and error envelopes", async () => {
    setCsrfToken("csrf-1");
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(new Response(null, { status: 204 }))
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockResolvedValueOnce(new Response("<html>502</html>", { status: 502 }))
      .mockResolvedValueOnce(
        jsonResponse(
          {
            request_id: "r-err",
            error: {
              code: "BAD_SIGNATURE",
              message: "Bad signature.",
              checks: { signature: "failed", scope: "not_evaluated" },
            },
          },
          422,
        ),
      );

    await logout();
    expect(getCsrfToken()).toBeNull();

    await expect(requestJson("/packs")).rejects.toMatchObject({ code: "BACKEND_UNREACHABLE" });
    await expect(requestJson("/packs")).rejects.toMatchObject({ code: "INVALID_RESPONSE", status: 502 });

    try {
      await requestJson("/packs/import", { method: "POST" });
      expect.unreachable("expected ApiError");
    } catch (err) {
      expect(err).toBeInstanceOf(ApiError);
      const apiErr = err as ApiError;
      expect(apiErr.status).toBe(422);
      expect(apiErr.code).toBe("BAD_SIGNATURE");
      expect(apiErr.requestId).toBe("r-err");
      expect(apiErr.checks?.scope).toBe("not_evaluated");
    }
  });

  it("discards stale in-flight responses after auth epoch changes and triggers 401 handler", async () => {
    let resolveFetch!: (val: Response) => void;
    vi.spyOn(globalThis, "fetch").mockImplementationOnce(
      () => new Promise<Response>((resolve) => { resolveFetch = resolve; }),
    );

    const pending = requestJson("/packs");
    bumpAuthEpoch();
    resolveFetch(jsonResponse({ request_id: "r-old", data: { packs: [] } }));
    await expect(pending).rejects.toBeInstanceOf(StaleSessionError);

    const onUnauth = vi.fn();
    setUnauthorizedHandler(onUnauth);
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      jsonResponse({ request_id: "r-401", error: { code: "AUTH_REQUIRED", message: "Auth required." } }, 401),
    );
    await expect(requestJson("/packs")).rejects.toMatchObject({ status: 401 });
    expect(onUnauth).toHaveBeenCalledTimes(1);
  });

  it("UI-R01/R02/R05: enforces deadline during body read, invalidates on malformed 401, and validates envelope shape", async () => {
    // UI-R01: slow body consumption triggers REQUEST_TIMEOUT
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: () => new Promise(() => {}),
    } as unknown as Response);
    await expect(requestJson("/packs", { timeoutMs: 25 })).rejects.toMatchObject({
      code: "REQUEST_TIMEOUT",
    });

    // UI-R02: malformed/HTML 401 still invalidates session
    const onUnauth = vi.fn();
    setUnauthorizedHandler(onUnauth);
    setCsrfToken("csrf-active");
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response("<html>401 Unauthorized</html>", { status: 401 }),
    );
    await expect(requestJson("/packs")).rejects.toMatchObject({ status: 401 });
    expect(onUnauth).toHaveBeenCalledTimes(1);
    expect(getCsrfToken()).toBeNull();

    // UI-R05: 200 {} and unexpected 204 reject as INVALID_RESPONSE
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(jsonResponse({}))
      .mockResolvedValueOnce(new Response(null, { status: 204 }));
    await expect(requestJson("/packs")).rejects.toMatchObject({ code: "INVALID_RESPONSE" });
    await expect(requestJson("/packs")).rejects.toMatchObject({ code: "INVALID_RESPONSE" });

    // UI-R01: user AbortController cancellation during body consumption classifies as ABORTED
    const abortCtrl = new AbortController();
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: () => new Promise(() => {}),
    } as unknown as Response);
    const pendingAbort = requestJson("/packs", { signal: abortCtrl.signal, timeoutMs: 5_000 });
    abortCtrl.abort();
    await expect(pendingAbort).rejects.toMatchObject({ code: "ABORTED" });

    // UI-R05: nested item validators reject malformed records
    const { isAskData, isAuditData, isPackSummary, isSearchData } = await import("../api/validators");
    expect(isPackSummary({ id: 1, title: "X", version: 1, access: "public", publisher: "p", doc_count: 1 })).toBe(false);
    expect(isSearchData({ hits: [{ citation_id: "BAD", pack_id: 1 }] })).toBe(false);
    expect(isAskData({ mode: "ai", answer: "", citations: [], model: "gemma4:e2b", elapsed_ms: 1 })).toBe(false);
    expect(isAuditData({ events: [{ id: 0 }], next_cursor: null })).toBe(false);
  });
});

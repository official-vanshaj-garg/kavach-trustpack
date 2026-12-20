import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { bumpAuthEpoch } from "../api/client";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Authentication and role navigation", () => {
  beforeEach(() => {
    bumpAuthEpoch();
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("shows Sign In on 401 /auth/me, handles 429 rate limit, and hides reviewer tabs for reader", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url === "/api/v1/auth/me") {
        return jsonResponse({ request_id: "r1", error: { code: "AUTH_REQUIRED", message: "Sign in." } }, 401);
      }
      if (url === "/api/v1/auth/login") {
        return jsonResponse({ request_id: "r2", error: { code: "RATE_LIMITED", message: "Too many attempts." } }, 429);
      }
      return jsonResponse({ request_id: "r-x", data: {} });
    });

    render(<App />);
    await screen.findByRole("heading", { name: "Sign in to KAVACH" });
    expect(screen.queryByText("Jai Hind!")).not.toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Username"), { target: { value: "demo-reader" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "bad" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    await screen.findByText(/RATE_LIMITED/);
    expect((screen.getByLabelText("Password") as HTMLInputElement).value).toBe("");
  });

  it("restores reader session from /auth/me without reviewer nav and clears state on logout", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url === "/api/v1/auth/me") {
        return jsonResponse({
          request_id: "r1",
          data: { user: { id: "reader-01", role: "reader" }, csrf_token: "csrf-reader" },
        });
      }
      if (url === "/api/v1/health") {
        return jsonResponse({
          request_id: "r2",
          data: { app: "KAVACH TrustPack", db: true, cedar_ready: true, ai_ready: false, model: "gemma4:e2b", version: "0.1.0" },
        });
      }
      if (url === "/api/v1/packs") {
        return jsonResponse({ request_id: "r3", data: { packs: [] } });
      }
      if (url === "/api/v1/auth/logout") {
        return new Response(null, { status: 204 });
      }
      return jsonResponse({ request_id: "r4", error: { code: "NOT_FOUND", message: "Not found." } }, 404);
    });

    render(<App />);
    await screen.findByRole("heading", { name: "Jai Hind! BAAZ (बाज़)" });
    fireEvent.click(screen.getByLabelText("Account · BAAZ (बाज़) · reader"));
    await screen.findByText("BAAZ (बाज़) · Fictional demo profile");
    await screen.findByText(/reader-01 · reader/);
    expect(screen.getByText("KAV-DEMO-017")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Manage Updates/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Activity History/i })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Sign in" })).toBeInTheDocument();
    });
  });

  it("shows actionable error if /auth/me returns 503 instead of faking a session", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      jsonResponse({ request_id: "r-503", error: { code: "STORAGE_ERROR", message: "Storage unavailable." } }, 503),
    );

    render(<App />);
    await screen.findByText(/STORAGE_ERROR/);
    expect(screen.getByRole("button", { name: "Sign in" })).toBeInTheDocument();
  });

  it("does not misrepresent failed logout as successful revocation", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url === "/api/v1/auth/me") {
        return jsonResponse({
          request_id: "r1",
          data: { user: { id: "reviewer-01", role: "reviewer" }, csrf_token: "csrf-rev" },
        });
      }
      if (url === "/api/v1/health") {
        return jsonResponse({
          request_id: "r2",
          data: { app: "KAVACH TrustPack", db: true, cedar_ready: true, ai_ready: false, model: "gemma4:e2b", version: "0.1.0" },
        });
      }
      if (url === "/api/v1/packs" || url.startsWith("/api/v1/audit")) {
        return jsonResponse({ request_id: "r3", data: { packs: [], events: [], next_cursor: null } });
      }
      if (url === "/api/v1/auth/logout") {
        return jsonResponse({ request_id: "r4", error: { code: "STORAGE_ERROR", message: "DB busy." } }, 503);
      }
      return jsonResponse({ request_id: "r5", data: {} });
    });

    render(<App />);
    await screen.findByRole("heading", { name: "Jai Hind! DHRUV (ध्रुव)" });
    fireEvent.click(screen.getByLabelText("Account · DHRUV (ध्रुव) · reviewer"));
    await screen.findByText("DHRUV (ध्रुव) · Fictional demo profile");
    await screen.findByText(/reviewer-01 · reviewer/);
    expect(screen.getByText("KAV-DEMO-001")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    await screen.findByText(/LOGOUT_FAILED/);
    expect(screen.getByText(/reviewer-01 · reviewer/)).toBeInTheDocument();
  });
});

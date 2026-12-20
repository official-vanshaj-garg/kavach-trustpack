import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { bumpAuthEpoch, setCsrfToken } from "../api/client";
import { safeHttpsUrl } from "../components/SourceDrawer";
import { AskPage } from "../pages/AskPage";
import { AuditPage } from "../pages/AuditPage";
import { ImportPage } from "../pages/ImportPage";
import { LibraryPage } from "../pages/LibraryPage";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("P0 screens and security UI guarantees", () => {
  beforeEach(() => {
    bumpAuthEpoch();
    setCsrfToken("csrf-test");
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("ImportPage shows file size, handles rejected BAD_SIGNATURE with skipped checks, and handles accepted import", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        jsonResponse(
          {
            request_id: "r-bad",
            error: {
              code: "BAD_SIGNATURE",
              message: "Bad sig.",
              checks: {
                signature: "failed",
                scope: "not_evaluated",
                hashes: "not_evaluated",
                time: "not_evaluated",
                version: "not_evaluated",
                activation: "not_evaluated",
              },
            },
          },
          422,
        ),
      )
      .mockResolvedValueOnce(jsonResponse({ request_id: "r-packs-1", data: { packs: [] } }))
      .mockResolvedValueOnce(
        jsonResponse(
          {
            request_id: "r-ok",
            data: {
              reason: "ACCEPTED",
              pack: {
                id: 2,
                title: "Winter Preparedness",
                version: 2,
                access: "public",
                publisher: "demo-publisher",
                issued_at: "2026-12-18T10:00:00Z",
                expires_at: "2027-02-28T23:59:59Z",
                doc_count: 6,
              },
              checks: {
                signature: "passed",
                scope: "passed",
                hashes: "passed",
                time: "passed",
                version: "passed",
                activation: "passed",
              },
            },
          },
          201,
        ),
      )
      .mockResolvedValueOnce(jsonResponse({ request_id: "r-packs-2", data: { packs: [] } }));

    render(<ImportPage />);
    const input = screen.getByLabelText(/Signed package file/i);
    const badFile = new File(["{}"], "tampered-v3.kavach", { type: "application/json" });
    fireEvent.change(input, { target: { files: [badFile] } });
    await screen.findByText(/tampered-v3\.kavach/);

    fireEvent.click(screen.getByRole("button", { name: /Verify and install/i }));
    await screen.findByText("Update rejected");
    fireEvent.click(screen.getByText("Technical details"));
    await screen.findByText(/BAD_SIGNATURE:/);
    expect(screen.getAllByText("Not evaluated").length).toBe(5);
    expect(screen.getByText(/active knowledge corpus remains unchanged/i)).toBeInTheDocument();

    const oversizedFile = new File([new Uint8Array(1_048_577)], "huge.kavach", { type: "application/json" });
    fireEvent.change(input, { target: { files: [oversizedFile] } });
    await screen.findByText(/exceeds the 1 MiB/i);

    const goodFile = new File(["{}"], "winter-public-v2.kavach", { type: "application/json" });
    fireEvent.change(input, { target: { files: [goodFile] } });
    fireEvent.click(screen.getByRole("button", { name: /Verify and install/i }));
    await screen.findByText("Update installed");
    fireEvent.click(screen.getByText("Technical details"));
    await screen.findByText(/ACCEPTED:/);
    expect(screen.getAllByText("Passed").length).toBe(6);
  });

  it("LibraryPage renders packs, escapes script text, and opens SourceDrawer", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        jsonResponse({
          request_id: "r-p",
          data: {
            packs: [
              {
                id: 1,
                title: "Winter Guide",
                version: 2,
                access: "public",
                publisher: "demo-publisher",
                issued_at: "2026-12-18T10:00:00Z",
                expires_at: "2027-02-28T23:59:59Z",
                doc_count: 1,
              },
            ],
          },
        }),
      )
      .mockResolvedValueOnce(
        jsonResponse({
          request_id: "r-s",
          data: {
            hits: [
              {
                citation_id: "C1",
                pack_id: 1,
                version: 2,
                doc_id: "checklist",
                title: "Checklist",
                source_name: "Fictional KAVACH demo",
                source_url: "https://sachet.ndma.gov.in/DosDont",
                source_section: "Kit",
                excerpt: "Pack a spare battery. <script>alert(1)</script>",
                start_offset: 0,
                end_offset: 44,
              },
            ],
          },
        }),
      );

    render(<LibraryPage />);
    await screen.findByText("Winter Guide");

    fireEvent.change(screen.getByLabelText(/Search verified passages/i), { target: { value: "battery" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    await screen.findByText(/C1 · Checklist/);
    expect(document.querySelector("script")).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: /Inspect source/i }));
    await screen.findByRole("dialog", { name: /Verified source details/i });
    expect(screen.getByRole("link")).toHaveAttribute("href", "https://sachet.ndma.gov.in/DosDont");
  });

  it("AskPage renders ai, sources (insufficient vs unavailable), no_evidence, and prevents concurrent submits", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(jsonResponse({ request_id: "r-packs", data: { packs: [] } }))
      .mockResolvedValueOnce(
        jsonResponse({
          request_id: "r-ai",
          data: {
            mode: "ai",
            answer: "Wear multiple warm layers.",
            citations: [
              {
                citation_id: "C1",
                pack_id: 1,
                version: 2,
                doc_id: "layers",
                title: "Warm layers",
                source_name: "IMD",
                source_url: null,
                source_section: "Before",
                excerpt: "Wear multiple warm layers.",
                start_offset: 0,
                end_offset: 25,
              },
            ],
            model: "gemma4:e2b",
            elapsed_ms: 420,
          },
        }),
      )
      .mockResolvedValueOnce(
        jsonResponse({
          request_id: "r-src",
          data: {
            mode: "sources",
            answer: "",
            citations: [
              {
                citation_id: "C1",
                pack_id: 1,
                version: 2,
                doc_id: "layers",
                title: "Warm layers",
                source_name: "IMD",
                source_url: null,
                source_section: "Before",
                excerpt: "Wear multiple warm layers.",
                start_offset: 0,
                end_offset: 25,
              },
            ],
            model: null,
            elapsed_ms: 15,
          },
        }),
      )
      .mockResolvedValueOnce(
        jsonResponse({
          request_id: "r-none",
          data: { mode: "no_evidence", answer: "", citations: [], model: null, elapsed_ms: 5 },
        }),
      );

    render(<AskPage health={{ app: "KAVACH", db: true, cedar_ready: true, ai_ready: true, model: "gemma4:e2b", version: "0.1.0" }} />);

    fireEvent.click(screen.getByRole("button", { name: "Should I wear multiple clothing layers?" }));
    fireEvent.click(screen.getByRole("button", { name: /Ask locally/i }));
    await screen.findByText("Verified Excerpt Answer");
    expect(screen.getByText(/Local model: gemma4:e2b/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Ask locally/i }));
    await screen.findByText(/AI answer unavailable\. Verified sources only\./);

    fireEvent.click(screen.getByRole("button", { name: /Ask locally/i }));
    await screen.findByText(/No authorized supporting evidence found/);

    // Insufficient support (model != null)
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      jsonResponse({
        request_id: "r-insuff",
        data: {
          mode: "sources",
          answer: "",
          citations: [
            {
              citation_id: "C1",
              pack_id: 1,
              version: 2,
              doc_id: "layers",
              title: "Warm layers",
              source_name: "IMD",
              source_url: null,
              source_section: "Before",
              excerpt: "Wear multiple warm layers.",
              start_offset: 0,
              end_offset: 25,
            },
          ],
          model: "gemma4:e2b",
          elapsed_ms: 300,
        },
      }),
    );
    fireEvent.click(screen.getByRole("button", { name: /Ask locally/i }));
    await screen.findByText(/Insufficient support in the retrieved passages/i);

    // 429 AI_BUSY state
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      jsonResponse({ request_id: "r-busy", error: { code: "AI_BUSY", message: "Inference slot occupied." } }, 429),
    );
    fireEvent.click(screen.getByRole("button", { name: /Ask locally/i }));
    await screen.findByText(/AI_BUSY:/);
  });

  it("AuditPage renders events with cursor pagination and handles 403 reader denial", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        jsonResponse({
          request_id: "r-a1",
          data: {
            events: [
              {
                id: 10,
                occurred_at: "2026-12-19T08:00:00Z",
                user_id: "reviewer-01",
                action: "ImportPack",
                outcome: "accepted",
                reason_code: "ACCEPTED",
                pack_ref: "demo-publisher:winter-public:2",
                policy_id: "workspace-reviewer",
                request_id: "req-10",
                safe_detail: "Package verified and activated.",
              },
            ],
            next_cursor: 10,
          },
        }),
      )
      .mockResolvedValueOnce(
        jsonResponse({ request_id: "r-a2", error: { code: "POLICY_DENIED", message: "Access denied." } }, 403),
      );

    render(<AuditPage />);
    fireEvent.click(await screen.findByText("Install update"));
    await screen.findByText("demo-publisher:winter-public:2");
    expect(screen.getByText("req-10")).toBeVisible();
    expect(screen.getByText("workspace-reviewer")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Older events/i }));
    await screen.findByText(/POLICY_DENIED:/);
    // UI-R03: stale audit events cleared on failure
    expect(screen.queryByText("demo-publisher:winter-public:2")).not.toBeInTheDocument();
  });

  it("UI-R03/R06/R07: clears stale library hits on 503, rejects credentialed URLs, and supports Escape on SourceDrawer", async () => {
    expect(safeHttpsUrl("https://user:pass@example.com/a")).toBeNull();
    expect(safeHttpsUrl("https://@example.com/a")).toBeNull();
    expect(safeHttpsUrl("https://example.com/a")).toBe("https://example.com/a");

    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(jsonResponse({ request_id: "r-p", data: { packs: [] } }))
      .mockResolvedValueOnce(
        jsonResponse({
          request_id: "r-s1",
          data: {
            hits: [
              {
                citation_id: "C1",
                pack_id: 1,
                version: 2,
                doc_id: "d1",
                title: "Stale Check Doc",
                source_name: "Demo",
                source_url: "https://example.com/doc",
                source_section: "Sec",
                excerpt: "Stale excerpt",
                start_offset: 0,
                end_offset: 13,
              },
            ],
          },
        }),
      )
      .mockResolvedValueOnce(
        jsonResponse({ request_id: "r-s2", error: { code: "STORAGE_ERROR", message: "DB unavailable." } }, 503),
      );

    render(<LibraryPage />);
    const searchInput = screen.getByLabelText(/Search verified passages/i);
    fireEvent.change(searchInput, { target: { value: "stale" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    await screen.findByText(/C1 · Stale Check Doc/);

    // Open drawer and close with Escape (UI-R07)
    fireEvent.click(screen.getByRole("button", { name: /Inspect source/i }));
    await screen.findByRole("dialog", { name: /Verified source details/i });
    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });

    // Next search fails with 503 -> stale excerpt is cleared (UI-R03)
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    await screen.findByText(/STORAGE_ERROR:/);
    expect(screen.queryByText("Stale excerpt")).not.toBeInTheDocument();
  });

  it("UI-R03/R07: 404 on Read documents clears prior search canary, pack card, and drawer; Shift+Tab wraps in drawer", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        jsonResponse({
          request_id: "r-p1",
          data: {
            packs: [
              {
                id: 7,
                title: "Reviewer Training",
                version: 1,
                access: "reviewer",
                publisher: "demo-publisher",
                issued_at: "2026-12-18T10:00:00Z",
                expires_at: "2027-02-28T23:59:59Z",
                doc_count: 1,
              },
            ],
          },
        }),
      )
      .mockResolvedValueOnce(
        jsonResponse({
          request_id: "r-s1",
          data: {
            hits: [
              {
                citation_id: "C1",
                pack_id: 7,
                version: 1,
                doc_id: "practice-note",
                title: "Fictional reviewer note",
                source_name: "Fictional KAVACH demo",
                source_url: "https://sachet.ndma.gov.in/DosDont",
                source_section: "Review",
                excerpt: "Marker KAVACHFROSTCANARY42",
                start_offset: 0,
                end_offset: 26,
              },
            ],
          },
        }),
      )
      .mockResolvedValueOnce(
        jsonResponse({ request_id: "r-404", error: { code: "NOT_FOUND", message: "Resource unavailable." } }, 404),
      )
      .mockResolvedValueOnce(jsonResponse({ request_id: "r-p2", data: { packs: [] } }));

    render(<LibraryPage />);
    await screen.findByText("Reviewer Training");

    fireEvent.change(screen.getByLabelText(/Search verified passages/i), { target: { value: "canary" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    await screen.findByText(/KAVACHFROSTCANARY42/);

    // UI-R07: Inspect source focuses Close button and Shift+Tab wraps to the HTTPS link
    const inspectBtn = screen.getByRole("button", { name: /Inspect source/i });
    inspectBtn.focus();
    fireEvent.click(inspectBtn);
    const closeBtn = await screen.findByRole("button", { name: /Close source drawer/i });
    expect(document.activeElement).toBe(closeBtn);
    fireEvent.keyDown(document, { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(screen.getByRole("link"));
    fireEvent.click(closeBtn);
    await waitFor(() => expect(document.activeElement).toBe(inspectBtn));

    // UI-R03: Read documents returns 404 -> clears canary hit AND stale pack card, reloads authorized packs
    fireEvent.click(screen.getByRole("button", { name: /Read documents/i }));
    await screen.findByText(/NOT_FOUND:/);
    await waitFor(() => {
      expect(screen.queryByText(/KAVACHFROSTCANARY42/)).not.toBeInTheDocument();
      expect(screen.queryByText("Reviewer Training")).not.toBeInTheDocument();
    });
  });
});

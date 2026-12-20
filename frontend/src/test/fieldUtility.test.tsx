import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import v1 from "../../../demo/content/winter-public-v1.json";
import v2 from "../../../demo/content/winter-public-v2.json";
import { App } from "../App";
import { bumpAuthEpoch } from "../api/client";
import { readCurrent } from "../components/currentSource";
import type { AuthData, PackSummary, PackDocumentsData } from "../types/api";

// Presentation fixtures only. The browser walkthrough exercises real local services.
const pack: PackSummary = {
  id: 2, version: 2, title: v2.title, access: "public", publisher: "demo-publisher",
  issued_at: "2026-12-20T00:00:00Z", expires_at: "2027-03-20T00:00:00Z", doc_count: 6,
};
function documents(version: number): PackDocumentsData {
  return {
    pack_id: version, version,
    documents: (version === 1 ? v1 : v2).documents.map(doc => ({ ...doc, sha256: "c".repeat(64) })),
  };
}
const layers = documents(2).documents.find(d => d.doc_id === "layers")!;
const hit = { ...layers, citation_id: "C1", pack_id: 2, version: 2, excerpt: layers.text,
  start_offset: 0, end_offset: layers.text.length };
const button = (name: string) => screen.getByRole("button", { name });
const click = (name: string) => fireEvent.click(button(name));
const secret = "Check the blue notebook 892";
const editor = () => screen.getByLabelText("Remember something? Note it here.");
let session: AuthData | null;
let packs: PackSummary[];
let docs: PackDocumentsData;
let deny: boolean;
let requests: string[];
let hits: typeof hit[];

function response(data: unknown, status = 200) {
  const result = status === 200 ? { data } : { error: { code: "DENIED", message: "Unavailable." } };
  return new Response(JSON.stringify({ request_id: "test", ...result }), { status });
}

beforeEach(() => {
  bumpAuthEpoch();
  packs = [{ ...pack }];
  docs = documents(2);
  session = { user: { id: "reader-01", role: "reader" }, csrf_token: "session-one" };
  deny = false;
  requests = [];
  hits = [hit];
  // jsdom lacks the native dialog lifecycle. Keyboard containment is checked in Chrome.
  Object.defineProperties(HTMLDialogElement.prototype, {
    showModal: { configurable: true, value(this: HTMLDialogElement) { this.setAttribute("open", ""); } },
    close: { configurable: true, value(this: HTMLDialogElement) { this.removeAttribute("open"); } },
  });
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const path = String(input).replace("/api/v1", "");
    requests.push(JSON.stringify([input, init?.headers, init?.body]));
    if (path === "/auth/me") return session ? response(session) : response(null, 401);
    if (path === "/auth/login") return response(session);
    if (path === "/auth/logout") return new Response(null, { status: 204 });
    if (path === "/health") return response({ app: "KAVACH", version: "test", model: "local",
      db: true, cedar_ready: true, ai_ready: false });
    if (path === "/packs") return response({ packs });
    if (path === "/search") return response({ hits });
    if (path.endsWith("/documents")) return deny ? response(null, 403) : response(docs);
    return response(null, 404);
  });
});

afterEach(() => {
  cleanup();
  Reflect.deleteProperty(HTMLDialogElement.prototype, "showModal");
  Reflect.deleteProperty(HTMLDialogElement.prototype, "close");
  vi.restoreAllMocks();
});

async function home() {
  render(<App />);
  await screen.findByText("Explore TrustLens");
  await screen.findByText("Clothing");
}
async function openNotes() {
  click("My Pocket Notes");
  return screen.findByRole("dialog", { name: "My Pocket Notes" });
}
function saveNote() {
  fireEvent.change(editor(), { target: { value: secret } });
  click("Save note");
}

describe("My Pocket Notes", () => {
  it("keeps a draft and notes across pages, edits and deletes locally without sending text", async () => {
    await home();
    const log = vi.spyOn(console, "log");
    await openNotes();
    expect(editor()).toHaveFocus();
    expect(editor()).toHaveAttribute("spellcheck", "false");
    expect(button("Save note")).toBeDisabled();
    const before = requests.length;
    saveNote();
    expect(requests).toHaveLength(before);
    fireEvent.change(editor(), { target: { value: "another idea" } });
    click("Close notes");
    click("Explore TrustLens");
    await openNotes();
    expect(editor()).toHaveValue("another idea");
    click("Cancel");
    click("Edit");
    fireEvent.change(screen.getByLabelText("Edit your note"), { target: { value: secret + "!" } });
    click("Save changes");
    expect(screen.getByText(secret + "!")).toBeVisible();
    click("Delete"); click("Keep");
    expect(screen.getByText(secret + "!")).toBeVisible();
    click("Delete"); click("Delete note");
    expect(screen.queryByText(secret + "!")).toBeNull();
    expect(requests.join(" ")).not.toContain(secret);
    expect(JSON.stringify(log.mock.calls)).not.toContain(secret);
    expect(localStorage.length + sessionStorage.length).toBe(0);
  });

  it("clears personal content when the account logs out and another signs in", async () => {
    await home(); await openNotes(); saveNote();
    click("Close notes"); click("Sign out");
    await screen.findByText("Sign in to KAVACH");
    expect(screen.queryByRole("button", { name: "My Pocket Notes" })).toBeNull();
    session = { user: { id: "reviewer-01", role: "reviewer" }, csrf_token: "session-two" };
    fireEvent.change(screen.getByLabelText("Username"), { target: { value: "demo-reviewer" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "test" } });
    click("Sign in");
    await screen.findByText("Explore TrustLens");
    await openNotes();
    expect(screen.queryByText(secret)).toBeNull();
    expect(editor()).toHaveValue("");
  });

  it.each(["expired", "other user", "same user, new session"])("discards a private drawer on focus after %s", async reason => {
    await home(); await openNotes(); saveNote();
    expect(screen.getByText(secret)).toBeVisible();
    session = reason === "expired" ? null : { user: { id: reason === "other user" ? "other" : "reader-01", role: "reader" },
      csrf_token: reason === "other user" ? "session-one" : "rotated" };
    fireEvent(window, new Event("focus"));
    await screen.findByText("Sign in to KAVACH");
    expect(screen.queryByText(secret)).toBeNull();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("detects expiry on the periodic check without waiting for another click", async () => {
    const interval = vi.spyOn(window, "setInterval");
    await home(); await openNotes(); saveNote();
    const handler = interval.mock.calls.find(call => call[1] === 15000)?.[0];
    if (typeof handler !== "function") throw new Error("No expiry check");
    session = null;
    await act(async () => handler());
    await screen.findByText("Sign in to KAVACH");
    expect(screen.queryByText(secret)).toBeNull();
  });

  it("opens an ID-only source with a fresh check and never replays it after supersession", async () => {
    await home(); click("Clothing");
    await screen.findByText(layers.text);
    click("Note this source"); await screen.findByText("Remove source link · v2");
    saveNote(); click("Check linked source · v2");
    await screen.findByText(layers.text);
    click("Close source · v2");
    packs = [{ ...pack, version: 3, id: 9 }];
    click("Check linked source · v2");
    await screen.findByText(/This version is unavailable/);
    expect(screen.queryByText(layers.text)).toBeNull();
    expect(screen.getByText(secret)).toBeVisible();
    expect(requests.join(" ")).not.toContain(secret);
  });

  it("withholds saved text if the session changes before the drawer opens", async () => {
    await home(); await openNotes(); saveNote();
    click("Close notes");
    session = { user: { id: "reviewer-01", role: "reviewer" }, csrf_token: "different" };
    click("My Pocket Notes");
    await screen.findByText("Sign in to KAVACH");
    expect(screen.queryByText(secret)).toBeNull();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("renders note input as inert text and rejects empty or oversized submissions", async () => {
    await home(); await openNotes();
    for (const text of ["    ", "A".repeat(1001)]) {
      fireEvent.change(editor(), { target: { value: text } });
      click("Save note");
      expect(screen.queryByRole("article")).toBeNull();
    }
    fireEvent.change(editor(), { target: { value: "<b>Personal draft</b>" } });
    click("Save note");
    expect(screen.getByText("<b>Personal draft</b>")).toBeVisible();
    expect(document.querySelector(".note b")).toBeNull();
  });
});

describe("Knowledge Watch and signed references", () => {
  it("records only an explicit review, flags a missing version and opens the eligible replacement", async () => {
    packs = [{ ...pack, id: 1, version: 1 }];
    docs = documents(1);
    await home(); click("Review v1");
    await screen.findByText("Mark v1 reviewed");
    click("Mark v1 reviewed");
    await screen.findByText("Reviewed · Open");
    packs = [pack]; docs = documents(2);
    click("Refresh status");
    await screen.findByText(/You reviewed version 1/);
    expect(screen.queryByText(documents(1).documents[5].text)).toBeNull();
    click("Review v2"); await screen.findByText(docs.documents[5].text);
    click("Mark v2 reviewed");
    await screen.findByText("Reviewed · Open");
    expect(screen.queryByText(/no longer listed/)).toBeNull();
  });

  it("checks every winter topic against the installed document", async () => {
    await home();
    for (const [index, name] of ["Prepare", "Clothing", "Cold wind", "Supplies", "Warnings"].entries()) {
      click(name);
      const dialog = await screen.findByRole("dialog");
      expect(within(dialog).getByText(docs.documents[index].text)).toBeVisible();
      expect(dialog.querySelectorAll("blockquote")).toHaveLength(1);
      click("Close source drawer");
    }
  });

  it("shows only eligible signed checklist items, completion, reset and cleared progress after update", async () => {
    packs = [{ ...pack, id: 1, version: 1 }]; docs = documents(1);
    await home(); click("My Readiness");
    const first = await screen.findAllByRole("checkbox");
    expect(first).toHaveLength(2);
    first.forEach(box => fireEvent.click(box));
    expect(screen.getByText(/Practice kit complete/)).toBeVisible();
    click("Reset checklist");
    expect(screen.getByText("0 of 2 packed")).toBeVisible();
    fireEvent.click(first[0]); click("Home");
    packs = [pack]; docs = documents(2);
    click("My Readiness");
    await screen.findByText("0 of 3 packed");
    expect(screen.getByLabelText("one spare torch battery")).not.toBeChecked();
  });

  it("discards a slower first quick reference after another topic is selected", async () => {
    await home();
    let finish!: (value: Response) => void;
    const delayed = new Promise<Response>(resolve => { finish = resolve; });
    vi.mocked(fetch).mockImplementationOnce(() => delayed);
    click("Clothing");
    click("Supplies");
    await screen.findByText(docs.documents[3].text);
    await act(async () => { finish(response({ packs })); });
    expect(screen.queryByText(layers.text)).toBeNull();
    expect(screen.getAllByRole("dialog")).toHaveLength(1);
  });

  it.each(["denied", "missing", "wrong pack", "wrong version", "duplicate"])("withholds a %s document on reopen", async reason => {
    await home();
    if (reason === "denied") deny = true;
    if (reason === "missing") packs = [];
    if (reason === "wrong pack") docs.pack_id++;
    if (reason === "wrong version") docs.version++;
    if (reason === "duplicate") docs.documents.push(layers);
    click("Clothing");
    await screen.findByRole("alert");
    expect(screen.queryByText(layers.text)).toBeNull();
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

describe("TrustLens", () => {
  it("separates runtime checks, actual publisher details, restricted actions and an exact receipt", async () => {
    await home(); click("Explore TrustLens");
    await screen.findByText("Database: Ready");
    click("Your access");
    expect(screen.getByText("Reader · reader-01")).toBeVisible();
    expect(screen.queryByText("Inspect Activity History")).toBeNull();
    click("Publisher");
    expect(screen.getByText(/demo-publisher · Expires/)).toBeVisible();
    expect(screen.queryByText("Check a signed update")).toBeNull();
    click("Document integrity"); click("Open Knowledge Passport");
    await screen.findByText("Knowledge passport");
    expect(screen.getAllByText("Document fingerprint · SHA-256")).toHaveLength(6);
    click("Close source drawer"); click("Source receipts"); click("See the warm layers receipt");
    await screen.findByText("Evidence receipt");
    expect(screen.getByText(layers.text)).toBeVisible();
    expect(requests.some(req => req.includes("/search") && req.includes("layers"))).toBe(true);
  });

  it("exposes reviewer navigation only in an authenticated reviewer view", async () => {
    session = { user: { id: "reviewer-01", role: "reviewer" }, csrf_token: "test" };
    await home(); click("Explore TrustLens"); await screen.findByText("Database: Ready");
    click("Your access");
    expect(button("Inspect Activity History")).toBeVisible();
    click("Current version");
    expect(button("Check a signed update")).toBeVisible();
  });

  it.each([{ version: 1 }, { pack_id: 7 }, { excerpt: "unrelated" }, { end_offset: 999 }])(
    "does not display inconsistent receipts %o", async change => {
      hits = [{ ...hit, ...change }];
      const result = await readCurrent({ packId: 2, version: 2, docId: "layers" }, new AbortController().signal, true);
      expect(result).toBeNull();
    },
  );

  it("uses only a user-activated link for the public inspiration", async () => {
    await home(); click("Explore TrustLens");
    await screen.findByText("Database: Ready");
    const link = screen.getByRole("link", { name: /iDEX DISC 9/ });
    expect(link).toHaveAttribute("href", "https://idex.gov.in//challenges-cpt/241");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    expect(requests.every(request => !request.includes("idex.gov.in"))).toBe(true);
    expect(screen.getByText(/no official endorsement/)).toBeVisible();
  });

  it("does not show an unavailable example as verified", async () => {
    await home(); packs = []; click("Explore TrustLens"); await screen.findByText("Database: Ready");
    click("Source receipts");
    await waitFor(() => expect(screen.getByText(/winter example is unavailable/)).toBeVisible());
    expect(screen.queryByText("See the warm layers receipt")).toBeNull();
  });
});

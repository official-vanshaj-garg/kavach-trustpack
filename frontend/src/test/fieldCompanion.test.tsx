import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import v1 from "../../../demo/content/winter-public-v1.json";
import v2 from "../../../demo/content/winter-public-v2.json";
import { demoProfile } from "../components/Profile";
import { SourceDrawer } from "../components/SourceDrawer";
import { readChecklist } from "../pages/KitPage";
import type { PackSummary, SignedDocument } from "../types/api";

const pack: PackSummary = {
  id: 2, title: v2.title, publisher: "demo-publisher", access: "public", version: 2,
  issued_at: "2026-12-18T10:00:00Z", expires_at: "2027-03-18T10:00:00Z",
  doc_count: v2.documents.length,
};

// The UI receives signed text after backend verification. This is only a rendering fixture.
function checklist(collection: typeof v2): SignedDocument {
  return { ...collection.documents.find(d => d.doc_id === "checklist")!, sha256: "a".repeat(64) };
}

const doc = checklist(v2);
const data = { pack_id: pack.id, version: pack.version, documents: [doc] };

afterEach(cleanup);

describe("Field Companion presentation", () => {
  it("never assigns a demo identity from a role alone", () => {
    expect(demoProfile({ id: "other", role: "reviewer" })).toBeNull();
    expect(demoProfile({ id: "reviewer-01", role: "reader" })).toBeNull();
  });

  it("uses only the explicit item phrases in the two demo versions", () => {
    const first = readChecklist({ ...pack, version: 1 }, { ...data, version: 1, documents: [checklist(v1)] });
    const second = readChecklist(pack, data);
    expect(first?.items).toEqual(["a torch", "a notebook"]);
    expect(second?.items).toEqual(["a torch", "a notebook", "one spare torch battery"]);
    expect(first?.key).not.toBe(second?.key);
    expect(readChecklist(pack, { ...data, documents: [{ ...doc, sha256: "b".repeat(64) }] })?.key)
      .not.toBe(second?.key);
  });

  it("withholds a checklist when the document response disagrees with the pack", () => {
    expect(readChecklist(pack, { ...data, pack_id: 3 })).toBeNull();
    expect(readChecklist(pack, { ...data, version: 1 })).toBeNull();
    expect(readChecklist(pack, { ...data, documents: [checklist(v1)] })).toBeNull();
  });

  it("does not guess at unfamiliar or ambiguous documents", () => {
    for (const documents of [
      [], [doc, doc], [{ ...doc, text: doc.text + " Extra text." }],
      [{ ...doc, source_name: "Another source" }], [{ ...doc, doc_id: "other" }],
    ]) {
      expect(readChecklist(pack, { ...data, documents })).toBeNull();
    }
  });

  it("presents the original signed passage with matching provenance and read-only access", () => {
    render(<SourceDrawer pack={pack} packDocs={{ packId: pack.id, version: 2, documents: [doc] }}
      onClose={() => {}} />);
    expect(screen.getByText(doc.text)).toBeVisible();
    expect(screen.getByText(doc.source_name)).toBeVisible();
    expect(screen.getByText(pack.publisher)).toBeVisible();
    expect(screen.getByText("18 Dec 2026")).toBeVisible();
    expect(screen.queryByRole("link")).toBeNull();
  });

  it("never attaches another collection’s publisher to a receipt", () => {
    render(<SourceDrawer pack={pack} mode="sources" evidence={{
      ...doc, pack_id: 3, version: 2, citation_id: "C1", excerpt: doc.text, start_offset: 0, end_offset: doc.text.length,
    }} onClose={() => {}} />);
    expect(screen.getByText("Sources only")).toBeVisible();
    expect(screen.getByText("TrustPack #3 · v2")).toBeVisible();
    expect(screen.queryByText(pack.publisher)).toBeNull();
    expect(screen.getByText(`[0, ${doc.text.length})`)).toBeVisible();
  });
});

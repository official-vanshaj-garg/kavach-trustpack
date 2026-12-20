import { getPackDocuments, listPacks } from "../api/packs";
import { searchEvidence } from "../api/search";
import type { Evidence, PackSummary, SignedDocument } from "../types/api";

// Keep references small. A reference never carries a title, passage or permission.
export interface PackRef { packId: number; version: number }
export interface DocumentRef extends PackRef { docId: string }
export interface CheckedSource {
  pack: PackSummary;
  documents: SignedDocument[];
  evidence?: Evidence;
}

export function winterPack(packs: PackSummary[]) {
  const candidates = packs.filter(p => p.access === "public" && p.publisher === "demo-publisher"
    && p.title === "Winter preparedness and fictional checklist");
  return candidates.length === 1 ? candidates[0] : undefined;
}

export async function readCurrent(
  ref: PackRef & { docId?: string }, signal: AbortSignal, receipt = false,
): Promise<CheckedSource | null> {
  const { packs } = await listPacks(signal);
  const pack = packs.find(p => p.id === ref.packId && p.version === ref.version);
  if (!pack || signal.aborted) return null;
  const data = await getPackDocuments(pack.id, signal);
  if (signal.aborted || data.pack_id !== pack.id || data.version !== pack.version) return null;
  const documents = ref.docId === undefined ? data.documents : data.documents.filter(d => d.doc_id === ref.docId);
  if (!documents.length || (ref.docId !== undefined && documents.length !== 1)) return null;
  if (!receipt) return { pack, documents };

  // TrustLens runs a fixed, scoped example. No user note or document text enters the query.
  const { hits } = await searchEvidence("layers", pack.id, signal);
  const doc = documents[0];
  const text = Array.from(doc.text);
  const evidence = hits.find(h => h.pack_id === pack.id && h.version === pack.version
    && h.doc_id === doc.doc_id && h.title === doc.title
    && h.source_name === doc.source_name && h.source_url === doc.source_url && h.source_section === doc.source_section
    && h.start_offset >= 0 && h.end_offset > h.start_offset
    && h.end_offset <= text.length
    && text.slice(h.start_offset, h.end_offset).join("") === h.excerpt);
  return evidence && !signal.aborted ? { pack, documents, evidence } : null;
}

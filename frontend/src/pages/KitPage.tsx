import { useEffect, useState } from "react";
import { ArrowRight, Backpack, BookOpen, RotateCcw } from "lucide-react";
import { ApiError, StaleSessionError } from "../api/client";
import { getPackDocuments, listPacks } from "../api/packs";
import { EmptyState } from "../components/EmptyState";
import { ErrorState } from "../components/ErrorState";
import { LoadingState } from "../components/LoadingState";
import { SourceAction } from "../components/SourceAction";
import { winterPack } from "../components/currentSource";
import { WinterReference } from "../components/WinterReference";
import type { PackDocumentsData, PackSummary, SignedDocument } from "../types/api";

export interface KitProgress {
  key: string;
  checked: number[];
}

interface Kit {
  pack: PackSummary;
  doc: SignedDocument;
  items: string[];
  key: string;
}

async function loadKit(signal: AbortSignal): Promise<Kit | null> {
  const { packs } = await listPacks(signal);
  const pack = winterPack(packs);
  if (!pack || signal.aborted) return null;
  const data = await getPackDocuments(pack.id, signal);
  return readChecklist(pack, data);
}

// Only interpret the two known fictional sentence formats. The caller must supply
// current, authorized documents. All labels are captured from the returned text.
export function readChecklist(pack: PackSummary, data: PackDocumentsData): Kit | null {
  if (data.pack_id !== pack.id || data.version !== pack.version) return null;
  const matches = data.documents.filter(d => d.doc_id === "checklist");
  const doc = matches[0];
  if (matches.length !== 1 || doc.source_name !== "Fictional KAVACH demo" || doc.source_section !== "Practice kit") return null;
  const parts = /^Fictional demo checklist v([12])\. Pack (a [a-z]+) and (a [a-z]+)\.(?: This demo revision added (one [a-z]+ [a-z]+ [a-z]+)\. Government guidance is unchanged\.)?$/.exec(doc.text);
  if (!parts || Number(parts[1]) !== pack.version || Boolean(parts[4]) !== (pack.version === 2)) return null;
  return { pack, doc, items: parts.slice(2).filter(Boolean), key: `${pack.id}/${pack.version}/${doc.sha256}` };
}

interface Props {
  progress: KitProgress | null;
  onProgress: (value: KitProgress | null) => void;
  onGuide: () => void;
}

export function KitPage({ progress, onProgress, onGuide }: Props) {
  const [kit, setKit] = useState<Kit | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiError | null>(null);
  const [initialKey] = useState(progress?.key);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    loadKit(signal).then(current => {
      if (signal.aborted) return;
      setKit(current);
      if (!current || current.key !== initialKey) onProgress(null);
    }).catch(err => {
      if (signal.aborted || err instanceof StaleSessionError) return;
      setError(err instanceof ApiError ? err : new ApiError(0, "LOAD_FAILED", "Open the Field Guide to retry."));
    }).finally(() => {
      if (!signal.aborted) setLoading(false);
    });
    return () => controller.abort();
  }, [initialKey, onProgress]);

  const checked = kit && progress?.key === kit.key ? progress.checked : [];
  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>My Readiness</h1>
          <p>Your practice checklist comes from the signed winter guide.</p>
        </div>
      </div>
      {loading ? <LoadingState message="Checking for a current practice kit…" /> : kit ? (
        <>
          <div className="kit-layout">
            <section className="card kit">
              <div className="spread">
                <h2>Winter essentials</h2>
                <span className="badge badge-accepted" aria-live="polite">{checked.length} of {kit.items.length} packed</span>
              </div>
              <progress value={checked.length} max={kit.items.length} aria-label="Personal packing progress" />
              <p className="kit-status" role="status">{checked.length === kit.items.length
                ? "Practice kit complete. Review the guide before heading out."
                : "Next to pack · " + kit.items.find((_, index) => !checked.includes(index))}</p>
              {kit.items.map((item, index) => (
                <label key={index} className="kit-item">
                  <input type="checkbox" checked={checked.includes(index)}
                    onChange={e => onProgress({ key: kit.key, checked: e.target.checked
                      ? [...checked, index] : checked.filter(i => i !== index) })} />
                  <span>{item}</span>
                </label>
              ))}
              <button type="button" className="link" disabled={!checked.length}
                onClick={() => onProgress(null)}><RotateCcw size={15} />Reset checklist</button>
            </section>
            <aside className="card kit-info">
              <div className="eyebrow"><Backpack size={18} />Fictional practice kit · v{kit.pack.version}</div>
              <h2>{kit.doc.title}</h2>
              <p>Checks stay in this session and clear on reload, sign out or a change to the checklist.</p>
              <SourceAction className="btn btn-secondary" target={{ packId: kit.pack.id, version: kit.pack.version, docId: kit.doc.doc_id }}>
                <BookOpen size={17} />View signed checklist
              </SourceAction>
            </aside>
          </div>
          <WinterReference pack={kit.pack} />
        </>
      ) : (
        <div className="card no-packs">
          {error ? <ErrorState {...error} /> : <EmptyState message="No supported fictional checklist is available in your current collections." />}
          <button className="link" type="button" onClick={onGuide}>Open Field Guide <ArrowRight size={16} /></button>
        </div>
      )}
    </div>
  );
}

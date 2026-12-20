import { useEffect, useRef } from "react";
import { BookOpen, ExternalLink, X } from "lucide-react";
import { usePocket } from "./PocketNotes";
import { PackFacts, Verified } from "./PackCard";
import type { AskMode, Evidence, PackSummary, SignedDocument } from "../types/api";

interface SourceDrawerProps {
  pack?: PackSummary;
  mode?: AskMode;
  evidence?: Evidence | null;
  packDocs?: { packId: number; version: number; documents: SignedDocument[] } | null;
  onClose: () => void;
  onReviewed?: () => void;
}

export function safeHttpsUrl(raw: string | null): string | null {
  if (!raw || !raw.startsWith("https://")) {
    return null;
  }
  const authority = raw.slice("https://".length).split(/[/?#]/, 1)[0];
  if (!authority || authority.includes("@")) {
    return null;
  }
  try {
    const parsed = new URL(raw);
    if (parsed.protocol !== "https:" || parsed.username || parsed.password || !parsed.hostname) {
      return null;
    }
    return parsed.toString();
  } catch {
    return null;
  }
}

export function SourceDrawer({ evidence, packDocs, pack, mode, onClose, onReviewed }: SourceDrawerProps) {
  const openNote = usePocket();
  function noteLink(docId: string) {
    if (!openNote || !bound) return null;
    return <button type="button" className="link" onClick={() => {
      onClose();
      openNote({ packId: bound.id, version: bound.version, docId });
    }}>Note this source</button>;
  }
  const bound = pack && pack.id === (packDocs?.packId ?? evidence?.pack_id)
    && pack.version === (packDocs?.version ?? evidence?.version) ? pack : null;
  const isOpen = Boolean(evidence || packDocs);
  const drawerRef = useRef<HTMLDivElement | null>(null);
  const closeBtnRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    if (!isOpen) {
      return;
    }
    const previousFocus =
      document.activeElement instanceof HTMLElement ? document.activeElement : null;
    closeBtnRef.current?.focus();

    function handleKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
        return;
      }
      if (e.key === "Tab" && drawerRef.current) {
        const focusables = Array.from(
          drawerRef.current.querySelectorAll<HTMLElement>(
            'summary, a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])',
          ),
        );
        if (focusables.length === 0) {
          e.preventDefault();
          return;
        }
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    }

    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      previousFocus?.focus();
    };
  }, [isOpen, onClose]);

  if (!isOpen) {
    return null;
  }

  return (
    <div className="drawer-backdrop" role="dialog" aria-modal="true" aria-label="Verified source details"
      onClick={event => { if (event.target === event.currentTarget) onClose(); }}>
      <div className="drawer" ref={drawerRef}>
        <div className="spread drawer-title">
          <div className="eyebrow"><BookOpen size={17} />{evidence ? "Evidence receipt" : "Knowledge passport"}</div>
          <button ref={closeBtnRef} type="button" className="btn-icon" onClick={onClose} aria-label="Close source drawer">
            <X size={20} aria-hidden="true" />
          </button>
        </div>
        <div className="drawer-body">
          {evidence && (
            <article>
              <div className="spread">
                <span className="badge badge-accepted">Citation {evidence.citation_id}</span>
                <span className="sub">{mode === "sources" ? "Sources only" : mode === "ai" ? "AI-selected excerpts" : "Search result"}</span>
              </div>
              <h2>{evidence.title}</h2>
              <blockquote className="quote-box">{evidence.excerpt}</blockquote>
              <Source document={evidence} />
              {noteLink(evidence.doc_id)}
              <dl className="facts">
                <div><dt>Document</dt><dd>{evidence.doc_id}</dd></div>
                <div><dt>Character range</dt><dd>[{evidence.start_offset}, {evidence.end_offset})</dd></div>
              </dl>
            </article>
          )}
          <div className="passport">
            <div className="spread">
              <strong>TrustPack #{packDocs?.packId ?? evidence?.pack_id} · v{packDocs?.version ?? evidence?.version}</strong>
              <Verified />
            </div>
            {bound && <><h2>{bound.title}</h2><PackFacts pack={bound} /></>}
            <p className="sub">Verification confirms the publisher and integrity of this signed version. It cannot establish factual accuracy.</p>
          </div>
          {packDocs && (
            <section className="documents">
              <h2>Document details</h2>
              {packDocs.documents.map(doc => (
                <article key={doc.doc_id}>
                  <h3>{doc.title}</h3>
                  <blockquote className="quote-box">{doc.text}</blockquote>
                  <Source document={doc} />
                  <details className="digest">
                    <summary>Document fingerprint · SHA-256</summary>
                    <code>{doc.sha256}</code>
                  </details>
                  {noteLink(doc.doc_id)}
                </article>
              ))}
            </section>
          )}
          {onReviewed && bound && <button className="btn btn-primary" type="button" onClick={onReviewed}>
            Mark v{bound.version} reviewed
          </button>}
        </div>
      </div>
    </div>
  );
}

function Source({ document }: { document: Evidence | SignedDocument }) {
  const url = safeHttpsUrl(document.source_url);
  return (
    <div className="source">
      <strong>{document.source_name}</strong>
      <p>{document.source_section}</p>
      {url && <a href={url} target="_blank" rel="noopener noreferrer">
        External source · requires internet <ExternalLink size={13} aria-hidden="true" />
      </a>}
    </div>
  );
}

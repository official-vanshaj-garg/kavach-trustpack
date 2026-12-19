import { useEffect, useRef } from "react";
import { BookOpen, ExternalLink, X } from "lucide-react";
import type { Evidence, SignedDocument } from "../types/api";

interface SourceDrawerProps {
  evidence?: Evidence | null;
  packDocs?: { packId: number; version: number; documents: SignedDocument[] } | null;
  onClose: () => void;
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

export function SourceDrawer({ evidence, packDocs, onClose }: SourceDrawerProps) {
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
            'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])',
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

  const evidenceUrl = evidence ? safeHttpsUrl(evidence.source_url) : null;

  return (
    <div
      className="drawer-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label="Verified source details"
    >
      <div className="drawer" ref={drawerRef}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 16 }}>
          <h2 style={{ margin: 0, display: "flex", alignItems: "center", gap: 8 }}>
            <BookOpen size={20} aria-hidden="true" />
            {evidence
              ? `Citation ${evidence.citation_id}`
              : `Pack #${packDocs?.packId} (v${packDocs?.version})`}
          </h2>
          <button
            ref={closeBtnRef}
            type="button"
            className="btn btn-secondary"
            onClick={onClose}
            aria-label="Close source drawer"
          >
            <X size={16} aria-hidden="true" />
            Close
          </button>
        </div>

        {evidence && (
          <div>
            <p className="meta-row">
              <span>Document: {evidence.doc_id}</span>
              <span>Version: v{evidence.version}</span>
              <span>Section: {evidence.source_section}</span>
            </p>
            <h3>{evidence.title}</h3>
            <p style={{ fontSize: 14, color: "var(--muted)" }}>
              Source: {evidence.source_name}
            </p>
            <div className="quote-box">{evidence.excerpt}</div>
            {evidenceUrl && (
              <p style={{ fontSize: 13, color: "var(--muted)" }}>
                External source (requires internet):{" "}
                <a href={evidenceUrl} target="_blank" rel="noopener noreferrer">
                  {evidenceUrl} <ExternalLink size={12} aria-hidden="true" />
                </a>
              </p>
            )}
          </div>
        )}

        {packDocs && (
          <div style={{ display: "grid", gap: 16 }}>
            {packDocs.documents.map((doc) => {
              const docUrl = safeHttpsUrl(doc.source_url);
              return (
                <article key={doc.doc_id} className="card" style={{ marginBottom: 0 }}>
                  <div className="meta-row" style={{ marginBottom: 6 }}>
                    <span>{doc.doc_id}</span>
                    <span>{doc.source_section}</span>
                  </div>
                  <h3 style={{ marginBottom: 4 }}>{doc.title}</h3>
                  <p style={{ fontSize: 13, color: "var(--muted)", marginTop: 0 }}>
                    {doc.source_name}
                  </p>
                  <div className="quote-box">{doc.text}</div>
                  {docUrl && (
                    <p style={{ fontSize: 12, color: "var(--muted)", marginBottom: 0 }}>
                      External source (requires internet):{" "}
                      <a href={docUrl} target="_blank" rel="noopener noreferrer">
                        {docUrl} <ExternalLink size={12} aria-hidden="true" />
                      </a>
                    </p>
                  )}
                </article>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}

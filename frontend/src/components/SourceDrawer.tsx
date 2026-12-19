import { BookOpen, X } from "lucide-react";
import type { Evidence, SignedDocument } from "../types/api";

interface SourceDrawerProps {
  evidence?: Evidence | null;
  packDocs?: { packId: number; version: number; documents: SignedDocument[] } | null;
  onClose: () => void;
}

export function SourceDrawer({ evidence, packDocs, onClose }: SourceDrawerProps) {
  if (!evidence && !packDocs) {
    return null;
  }

  return (
    <div className="drawer-backdrop" role="dialog" aria-modal="true" aria-label="Verified source details">
      <div className="drawer">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 16 }}>
          <h2 style={{ margin: 0, display: "flex", alignItems: "center", gap: 8 }}>
            <BookOpen size={20} aria-hidden="true" />
            {evidence ? `Citation ${evidence.citation_id}` : `Pack #${packDocs?.packId} (v${packDocs?.version})`}
          </h2>
          <button type="button" className="btn btn-secondary" onClick={onClose} aria-label="Close source drawer">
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
            <p style={{ fontSize: 14, color: "var(--muted)" }}>Source: {evidence.source_name}</p>
            <div className="quote-box">{evidence.excerpt}</div>
            {evidence.source_url && (
              <p style={{ fontSize: 13, color: "var(--muted)" }}>
                External reference (requires internet): <code>{evidence.source_url}</code>
              </p>
            )}
          </div>
        )}

        {packDocs && (
          <div style={{ display: "grid", gap: 16 }}>
            {packDocs.documents.map((doc) => (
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
                {doc.source_url && (
                  <p style={{ fontSize: 12, color: "var(--muted)", marginBottom: 0 }}>
                    External reference (requires internet): <code>{doc.source_url}</code>
                  </p>
                )}
              </article>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

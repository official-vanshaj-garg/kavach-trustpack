import { BookOpen } from "lucide-react";
import type { Evidence } from "../types/api";

interface EvidenceCardProps {
  evidence: Evidence;
  onInspect: (evidence: Evidence) => void;
  showExcerpt?: boolean;
}

export function EvidenceCard({ evidence, onInspect, showExcerpt = true }: EvidenceCardProps) {
  return (
    <article className="card" style={{ marginBottom: 0 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
        <strong>
          {evidence.citation_id} · {evidence.title}
        </strong>
        <button
          type="button"
          className="btn btn-secondary"
          onClick={() => onInspect(evidence)}
        >
          <BookOpen size={16} aria-hidden="true" />
          Inspect source
        </button>
      </div>
      <p className="meta-row" style={{ margin: "6px 0 0" }}>
        <span>Pack v{evidence.version}</span>
        <span>{evidence.source_name}</span>
        <span>{evidence.source_section}</span>
      </p>
      {showExcerpt && (
        <div className="quote-box" style={{ marginBottom: 0 }}>
          {evidence.excerpt}
        </div>
      )}
    </article>
  );
}

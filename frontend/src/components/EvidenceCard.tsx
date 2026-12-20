import { BookOpen } from "lucide-react";
import type { Evidence } from "../types/api";

interface EvidenceCardProps {
  evidence: Evidence;
  onInspect: (evidence: Evidence) => void;
  showExcerpt?: boolean;
}

export function EvidenceCard({ evidence, onInspect, showExcerpt = true }: EvidenceCardProps) {
  return (
    <article className="evidence">
      <div className="spread">
        <h3>{evidence.citation_id} · {evidence.title}</h3>
        <span className="badge badge-neutral">TrustPack v{evidence.version}</span>
      </div>
      {showExcerpt && <blockquote className="quote-box">{evidence.excerpt}</blockquote>}
      <div className="source-row">
        <div><strong>{evidence.source_name}</strong><p>{evidence.source_section}</p></div>
        <button type="button" className="link" onClick={() => onInspect(evidence)}>
          <BookOpen size={17} aria-hidden="true" /> Inspect source
        </button>
      </div>
    </article>
  );
}

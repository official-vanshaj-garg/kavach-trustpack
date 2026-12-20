import { BookOpen, Snowflake } from "lucide-react";
import type { PackSummary } from "../types/api";

interface PackCardProps {
  pack: PackSummary;
  onOpenDocuments?: (packId: number) => void;
}

export function PackCard({ pack, onOpenDocuments }: PackCardProps) {
  return (
    <article className="card" style={{ marginBottom: 0 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
        <strong style={{ display: "flex", alignItems: "center", gap: 6 }}>
          <Snowflake size={16} aria-hidden="true" />
          {pack.title}
        </strong>
        <span className="badge badge-accepted">v{pack.version}</span>
      </div>

      <p className="meta-row" style={{ margin: "8px 0 0" }}>
        <span>Publisher: {pack.publisher}</span>
        <span>Access: {pack.access}</span>
        <span>Docs: {pack.doc_count}</span>
      </p>
      <p className="meta-row" style={{ margin: "4px 0 0" }}>
        <span>Issued: {pack.issued_at}</span>
        <span>Expires: {pack.expires_at}</span>
      </p>

      {onOpenDocuments && (
        <div style={{ marginTop: 12 }}>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => onOpenDocuments(pack.id)}
          >
            <BookOpen size={16} aria-hidden="true" />
            Read documents
          </button>
        </div>
      )}
    </article>
  );
}

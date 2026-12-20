import { ArrowRight, BookOpen, LockKeyhole, ShieldCheck, Snowflake } from "lucide-react";
import type { PackSummary } from "../types/api";

export function formatDate(value: string, time = false) {
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return value;
  return date.toLocaleString("en-GB", {
    day: "numeric", month: "short", year: "numeric", timeZone: "UTC",
    ...(time ? { hour: "2-digit", minute: "2-digit", second: "2-digit" } : {}),
  });
}

export function PackIcon({ pack }: { pack: PackSummary }) {
  const Icon = pack.access === "reviewer" ? LockKeyhole : Snowflake;
  return <span className="pack-icon"><Icon size={23} aria-hidden="true" /></span>;
}

export function Verified() {
  return <span className="badge badge-accepted"><ShieldCheck size={15} aria-hidden="true" />Verified</span>;
}

export function PackFacts({ pack }: { pack: PackSummary }) {
  return (
    <dl className="facts">
      <div><dt>Publisher</dt><dd>{pack.publisher}</dd></div>
      <div><dt>Access</dt><dd>{pack.access === "public" ? "Public" : "Reviewer only"}</dd></div>
      <div><dt>Issued</dt><dd><time dateTime={pack.issued_at}>{formatDate(pack.issued_at)}</time></dd></div>
      <div><dt>Expires</dt><dd><time dateTime={pack.expires_at} title={pack.expires_at}>{formatDate(pack.expires_at)}</time></dd></div>
    </dl>
  );
}

interface PackCardProps {
  pack: PackSummary;
  onOpenDocuments: (packId: number) => void;
}

export function PackCard({ pack, onOpenDocuments }: PackCardProps) {
  return (
    <article className="card pack">
      <div className="spread"><PackIcon pack={pack} /><Verified /></div>
      <h3>{pack.title}</h3>
      <p className="sub">Version {pack.version} · {pack.doc_count} {pack.doc_count === 1 ? "document" : "documents"}</p>
      <PackFacts pack={pack} />
      <button type="button" className="btn btn-secondary" onClick={() => onOpenDocuments(pack.id)}>
        <BookOpen size={17} aria-hidden="true" /> Read documents <ArrowRight size={16} aria-hidden="true" />
      </button>
    </article>
  );
}

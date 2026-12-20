import { AlertCircle } from "lucide-react";
import type { CheckState } from "../types/api";
import { CheckStateBadge } from "./StatusBadge";

const CHECK_LABELS: Record<string, string> = {
  signature: "Ed25519 signature & trusted publisher key",
  scope: "Publisher, collection & access scope",
  hashes: "Document SHA-256 integrity",
  time: "Server UTC issue & expiry window",
  version: "Monotonic high-water version check",
  activation: "Atomic SQLite & FTS5 activation",
};

export function VerificationChecks({ checks }: { checks: Record<string, CheckState> }) {
  const entries = Object.entries(checks);
  if (entries.length === 0) {
    return null;
  }

  return (
    <section className="card" aria-label="Backend verification checks">
      <h2 style={{ display: "flex", alignItems: "center", gap: 8 }}>
        <AlertCircle size={18} aria-hidden="true" />
        Verification Checks
      </h2>
      <ul className="checks-list">
        {entries.map(([key, state]) => (
          <li key={key} className="check-row">
            <span>{CHECK_LABELS[key] ?? key}</span>
            <CheckStateBadge state={state} />
          </li>
        ))}
      </ul>
    </section>
  );
}

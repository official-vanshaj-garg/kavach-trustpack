import type { CheckState } from "../types/api";
import { CheckStateBadge } from "./StatusBadge";

const CHECK_LABELS: Record<string, string> = {
  signature: "Publisher signature",
  scope: "Publisher permissions",
  hashes: "Document integrity",
  time: "Issue and expiry dates",
  version: "Version order",
  activation: "Installation and indexing",
};

export function VerificationChecks({ checks }: { checks: Record<string, CheckState> }) {
  const entries = Object.entries(checks);
  if (entries.length === 0) {
    return null;
  }

  return (
    <section aria-label="Backend verification checks">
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

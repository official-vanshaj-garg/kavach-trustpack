import { AlertTriangle, CheckCircle2, MinusCircle, XCircle } from "lucide-react";
import type { CheckState } from "../types/api";

export function CheckStateBadge({ state }: { state: CheckState }) {
  if (state === "passed") {
    return (
      <span className="badge badge-accepted">
        <CheckCircle2 size={14} aria-hidden="true" />
        Passed
      </span>
    );
  }
  if (state === "failed") {
    return (
      <span className="badge badge-rejected">
        <XCircle size={14} aria-hidden="true" />
        Failed
      </span>
    );
  }
  return (
    <span className="badge badge-neutral">
      <MinusCircle size={14} aria-hidden="true" />
      Not evaluated
    </span>
  );
}

export function ReadinessBadge({ ready, label }: { ready: boolean; label: string }) {
  if (ready) {
    return (
      <span className="badge badge-accepted">
        <CheckCircle2 size={14} aria-hidden="true" />
        {label}: Ready
      </span>
    );
  }
  return (
    <span className="badge badge-review">
      <AlertTriangle size={14} aria-hidden="true" />
      {label}: Unavailable
    </span>
  );
}

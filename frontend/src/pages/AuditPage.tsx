import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, ChevronRight, RefreshCw, XCircle } from "lucide-react";
import { listAudit } from "../api/audit";
import { ApiError, StaleSessionError } from "../api/client";
import { EmptyState } from "../components/EmptyState";
import { ErrorState } from "../components/ErrorState";
import { LoadingState } from "../components/LoadingState";
import { formatDate } from "../components/PackCard";
import type { AuditEvent } from "../types/api";

const actions: Record<string, string> = {
  ImportPack: "Install update",
  ListPacks: "List collections",
  ViewPack: "Read collection",
  QueryPack: "Find passages",
  ViewAudit: "Read activity",
};

export function AuditPage() {
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [nextCursor, setNextCursor] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<{ code: string; message: string; requestId?: string | null } | null>(null);

  const loadPage = useCallback(async (beforeId?: number, signal?: AbortSignal) => {
    setLoading(true);
    setError(null);
    setEvents([]);
    setNextCursor(null);
    try {
      const data = await listAudit(50, beforeId, signal);
      setEvents(data.events);
      setNextCursor(data.next_cursor);
    } catch (err) {
      if (signal?.aborted || err instanceof StaleSessionError) {
        return;
      }
      setError(
        err instanceof ApiError
          ? { code: err.code, message: err.message, requestId: err.requestId }
          : { code: "AUDIT_FAILED", message: "Failed to load audit log." },
      );
    } finally {
      if (!signal?.aborted) {
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadPage(undefined, controller.signal);
    return () => controller.abort();
  }, [loadPage]);

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>Activity History</h1>
          <p>Review local update and access decisions. Open an event for technical details.</p>
        </div>
        <button type="button" className="btn btn-secondary" onClick={() => void loadPage()} disabled={loading}>
          <RefreshCw size={16} aria-hidden="true" />Refresh
        </button>
      </div>
      {error && <ErrorState {...error} />}
      {!error && (
        <section className="card history" aria-label="Recorded events">
          {loading ? <LoadingState message="Loading activity…" /> : events.length === 0 ? (
            <EmptyState message="No events recorded yet." />
          ) : (
            <>
              {events.map(ev => {
                const success = ev.outcome === "accepted";
                const OutcomeIcon = success ? CheckCircle2 : XCircle;
                return (
                  <details className="event" key={ev.id}>
                    <summary>
                      <span className={`badge ${success ? "badge-accepted" : "badge-rejected"}`}>
                        <OutcomeIcon size={15} aria-hidden="true" />{ev.outcome}
                      </span>
                      <span className="event-action"><strong>{actions[ev.action] ?? ev.action}</strong>
                        <small>{ev.safe_detail || ev.reason_code}</small>
                      </span>
                      <time dateTime={ev.occurred_at}>{formatDate(ev.occurred_at, true)} UTC</time>
                      <ChevronRight size={18} aria-hidden="true" />
                    </summary>
                    <dl className="facts">
                      {[
                        ["Reason", ev.reason_code], ["Action", ev.action], ["Package", ev.pack_ref],
                        ["Account", ev.user_id], ["Cedar policy ID", ev.policy_id], ["Request ID", ev.request_id],
                        ["Recorded at", ev.occurred_at],
                      ].map(([label, value]) => <div key={label}><dt>{label}</dt><dd><code>{value ?? "—"}</code></dd></div>)}
                    </dl>
                  </details>
                );
              })}
              {nextCursor !== null && <button type="button" className="btn btn-secondary" onClick={() => void loadPage(nextCursor)}>
                Older events <ChevronRight size={16} aria-hidden="true" />
              </button>}
            </>
          )}
        </section>
      )}
    </div>
  );
}

import { useCallback, useEffect, useState } from "react";
import { ChevronRight, RefreshCw } from "lucide-react";
import { listAudit } from "../api/audit";
import { ApiError, StaleSessionError } from "../api/client";
import { EmptyState } from "../components/EmptyState";
import { ErrorState } from "../components/ErrorState";
import { LoadingState } from "../components/LoadingState";
import type { AuditEvent } from "../types/api";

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
    <div>
      <div className="page-header">
        <div>
          <h1>Security Audit Log</h1>
          <p>
            Reviewer-only local event log (local SQLite records; not tamper-proof against local OS admin access).
          </p>
        </div>
        <button type="button" className="btn btn-secondary" onClick={() => void loadPage()} disabled={loading}>
          <RefreshCw size={16} aria-hidden="true" />
          Refresh
        </button>
      </div>

      {error && <ErrorState code={error.code} message={error.message} requestId={error.requestId} />}

      <section className="card">
        {loading ? (
          <LoadingState message="Loading audit events..." />
        ) : events.length === 0 ? (
          <EmptyState message="No audit events recorded yet." />
        ) : (
          <>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Time (UTC)</th>
                    <th>Action</th>
                    <th>Outcome</th>
                    <th>Reason</th>
                    <th>Package</th>
                    <th>Policy ID</th>
                    <th>Request ID</th>
                    <th>Detail</th>
                  </tr>
                </thead>
                <tbody>
                  {events.map((ev) => (
                    <tr key={ev.id}>
                      <td>{ev.occurred_at}</td>
                      <td>{ev.action}</td>
                      <td>
                        <span className={`badge ${ev.outcome === "accepted" ? "badge-accepted" : "badge-rejected"}`}>
                          {ev.outcome}
                        </span>
                      </td>
                      <td><code>{ev.reason_code}</code></td>
                      <td>{ev.pack_ref ?? "—"}</td>
                      <td>{ev.policy_id ?? "—"}</td>
                      <td><code>{ev.request_id}</code></td>
                      <td>{ev.safe_detail}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {nextCursor !== null && (
              <div style={{ marginTop: 16, display: "flex", justifyContent: "flex-end" }}>
                <button type="button" className="btn btn-secondary" onClick={() => void loadPage(nextCursor)}>
                  Older events
                  <ChevronRight size={16} aria-hidden="true" />
                </button>
              </div>
            )}
          </>
        )}
      </section>
    </div>
  );
}

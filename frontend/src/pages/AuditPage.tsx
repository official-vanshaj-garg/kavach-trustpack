import { useEffect, useState } from "react";
import { AlertCircle, ChevronRight, RefreshCw } from "lucide-react";
import { ApiError, api } from "../api/client";
import type { AuditEvent } from "../types/api";

export function AuditPage() {
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [nextCursor, setNextCursor] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function loadPage(beforeId?: number) {
    setLoading(true);
    setError(null);
    try {
      const data = await api.listAudit(50, beforeId);
      setEvents(data.events);
      setNextCursor(data.next_cursor);
    } catch (err) {
      setError(err instanceof ApiError ? `${err.code}: ${err.message}` : "Failed to load audit log.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadPage();
  }, []);

  return (
    <div>
      <div className="page-header" style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 16, flexWrap: "wrap" }}>
        <div>
          <h1>Security Audit Log</h1>
          <p>Reviewer-only local audit trail of import verification outcomes and denied protected requests.</p>
        </div>
        <button type="button" className="btn btn-secondary" onClick={() => void loadPage()} disabled={loading}>
          <RefreshCw size={16} aria-hidden="true" />
          Refresh
        </button>
      </div>

      {error && (
        <div className="alert alert-error" role="alert">
          <AlertCircle size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
          <span>{error}</span>
        </div>
      )}

      <section className="card">
        {loading ? (
          <p style={{ color: "var(--muted)", margin: 0 }}>Loading audit events...</p>
        ) : events.length === 0 ? (
          <p style={{ color: "var(--muted)", margin: 0 }}>No audit events recorded yet.</p>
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

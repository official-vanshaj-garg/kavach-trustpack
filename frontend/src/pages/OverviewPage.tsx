import { useCallback, useEffect, useState } from "react";
import { RefreshCw, ShieldCheck, Snowflake } from "lucide-react";
import { fetchHealth } from "../api/auth";
import { listAudit } from "../api/audit";
import { ApiError, StaleSessionError } from "../api/client";
import { listPacks } from "../api/packs";
import { EmptyState } from "../components/EmptyState";
import { ErrorState } from "../components/ErrorState";
import { LoadingState } from "../components/LoadingState";
import { PackCard } from "../components/PackCard";
import type { WorkspaceTab } from "../components/Sidebar";
import { ReadinessBadge } from "../components/StatusBadge";
import type { AuditEvent, HealthData, PackSummary, UserInfo } from "../types/api";

interface OverviewPageProps {
  user: UserInfo;
  onHealthUpdate: (health: HealthData | null) => void;
  onNavigate: (tab: WorkspaceTab) => void;
}

export function OverviewPage({ user, onHealthUpdate, onNavigate }: OverviewPageProps) {
  const [health, setHealth] = useState<HealthData | null>(null);
  const [healthErr, setHealthErr] = useState<{ code: string; message: string; requestId?: string | null } | null>(null);
  const [packs, setPacks] = useState<PackSummary[] | null>(null);
  const [packsErr, setPacksErr] = useState<{ code: string; message: string; requestId?: string | null } | null>(null);
  const [recentAudit, setRecentAudit] = useState<AuditEvent[] | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setHealth(null);
    onHealthUpdate(null);
    setPacks(null);
    setRecentAudit(null);
    setHealthErr(null);
    setPacksErr(null);

    const tasks: [
      Promise<HealthData>,
      Promise<{ packs: PackSummary[] }>,
      Promise<{ events: AuditEvent[] }> | null,
    ] = [
      fetchHealth(signal),
      listPacks(signal),
      user.role === "reviewer" ? listAudit(5, undefined, signal) : null,
    ];

    const [hRes, pRes, aRes] = await Promise.allSettled([
      tasks[0],
      tasks[1],
      tasks[2] ?? Promise.resolve(null),
    ]);

    if (signal?.aborted) {
      return;
    }

    if (hRes.status === "fulfilled") {
      setHealth(hRes.value);
      onHealthUpdate(hRes.value);
    } else if (!(hRes.reason instanceof StaleSessionError)) {
      setHealth(null);
      onHealthUpdate(null);
      const err = hRes.reason;
      setHealthErr(
        err instanceof ApiError
          ? { code: err.code, message: err.message, requestId: err.requestId }
          : { code: "HEALTH_UNAVAILABLE", message: "Health endpoint unavailable." },
      );
    }

    if (pRes.status === "fulfilled") {
      setPacks(pRes.value.packs);
    } else if (!(pRes.reason instanceof StaleSessionError)) {
      setPacks(null);
      const err = pRes.reason;
      setPacksErr(
        err instanceof ApiError
          ? { code: err.code, message: err.message, requestId: err.requestId }
          : { code: "PACKS_UNAVAILABLE", message: "Package listing unavailable." },
      );
    }

    if (aRes.status === "fulfilled" && aRes.value !== null) {
      setRecentAudit(aRes.value.events);
    } else {
      setRecentAudit(null);
    }

    setLoading(false);
  }, [onHealthUpdate, user.role]);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  return (
    <div>
      <div className="page-header">
        <div>
          <h1>Workspace Overview</h1>
          <p>
            Single-device, offline-first winter preparedness workspace. Independent student prototype — not an official military system.
          </p>
        </div>
        <button type="button" className="btn btn-secondary" onClick={() => void load()} disabled={loading}>
          <RefreshCw size={16} aria-hidden="true" />
          {loading ? "Refreshing..." : "Refresh status"}
        </button>
      </div>

      {healthErr && (
        <ErrorState code={healthErr.code} message={healthErr.message} requestId={healthErr.requestId} />
      )}

      <div className="grid-2">
        <section className="card" aria-label="Runtime readiness">
          <h2 style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <ShieldCheck size={20} aria-hidden="true" />
            Runtime Readiness
          </h2>
          {loading && !health ? (
            <LoadingState message="Checking local services..." />
          ) : health ? (
            <div style={{ display: "grid", gap: 10 }}>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
                <ReadinessBadge ready={health.db} label="SQLite DB" />
                <ReadinessBadge ready={health.cedar_ready} label="AWS Cedar" />
                <ReadinessBadge ready={health.ai_ready} label="Local AI" />
              </div>
              <p className="meta-row" style={{ margin: 0 }}>
                <span>Application: {health.app}</span>
                <span>Version: {health.version}</span>
                <span>Configured model: {health.model}</span>
              </p>
            </div>
          ) : (
            <EmptyState message="Readiness status is currently unavailable." />
          )}
        </section>

        <section className="card" aria-label="Workspace actions">
          <h2 style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <Snowflake size={20} aria-hidden="true" />
            Connection-Independent Workflow
          </h2>
          <p style={{ marginTop: 0, fontSize: 14, color: "var(--muted)" }}>
            Designed to operate locally on loopback without internet connectivity after initial setup. Every package import and read is verified and authorized on the backend.
          </p>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button type="button" className="btn btn-primary" onClick={() => onNavigate("library")}>
              Browse Knowledge
            </button>
            <button type="button" className="btn btn-secondary" onClick={() => onNavigate("ask")}>
              Ask a Question
            </button>
            {user.role === "reviewer" && (
              <button type="button" className="btn btn-secondary" onClick={() => onNavigate("import")}>
                Import TrustPack
              </button>
            )}
          </div>
        </section>
      </div>

      <section className="card" aria-label="Authorized knowledge packages">
        <h2>Authorized Current Packages</h2>
        {loading && packs === null ? (
          <LoadingState message="Loading authorized packages..." />
        ) : packsErr ? (
          <ErrorState code={packsErr.code} message={packsErr.message} requestId={packsErr.requestId} />
        ) : packs && packs.length > 0 ? (
          <div className="grid-2">
            {packs.map((pack) => (
              <PackCard key={pack.id} pack={pack} />
            ))}
          </div>
        ) : (
          <EmptyState message="No authorized active packages are installed yet." />
        )}
      </section>

      {user.role === "reviewer" && recentAudit && recentAudit.length > 0 && (
        <section className="card" aria-label="Recent reviewer audit events">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
            <h2 style={{ margin: 0 }}>Recent Audit Events</h2>
            <button type="button" className="btn btn-secondary" onClick={() => onNavigate("audit")}>
              View full log
            </button>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Time (UTC)</th>
                  <th>Action</th>
                  <th>Outcome</th>
                  <th>Reason</th>
                  <th>Package</th>
                </tr>
              </thead>
              <tbody>
                {recentAudit.map((ev) => (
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
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}

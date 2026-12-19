import { useEffect, useState } from "react";
import { AlertCircle, RefreshCw, ShieldCheck, Snowflake } from "lucide-react";
import { ApiError, api } from "../api/client";
import { ReadinessBadge } from "../components/StatusBadge";
import type { HealthData, PackSummary, UserInfo } from "../types/api";

interface OverviewPageProps {
  user: UserInfo;
  onNavigate: (tab: "library" | "ask" | "import" | "audit") => void;
}

export function OverviewPage({ user, onNavigate }: OverviewPageProps) {
  const [health, setHealth] = useState<HealthData | null>(null);
  const [packs, setPacks] = useState<PackSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  async function load() {
    setLoading(true);
    setError(null);
    try {
      const [hRes, pRes] = await Promise.allSettled([api.health(), api.listPacks()]);
      if (hRes.status === "fulfilled") {
        setHealth(hRes.value);
      } else {
        setHealth(null);
        const err = hRes.reason;
        setError(err instanceof ApiError ? `${err.code}: ${err.message}` : "Health check failed.");
      }
      if (pRes.status === "fulfilled") {
        setPacks(pRes.value.packs);
      } else {
        setPacks(null);
      }
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  return (
    <div>
      <div className="page-header" style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 16, flexWrap: "wrap" }}>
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

      {error && (
        <div className="alert alert-warning" role="alert">
          <AlertCircle size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
          <span>{error}</span>
        </div>
      )}

      <div className="grid-2">
        <section className="card" aria-label="Local service readiness">
          <h2 style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <ShieldCheck size={20} aria-hidden="true" />
            Local Readiness
          </h2>
          {health ? (
            <div style={{ display: "grid", gap: 10 }}>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
                <ReadinessBadge ready={health.db} label="SQLite DB" />
                <ReadinessBadge ready={health.cedar_ready} label="AWS Cedar" />
                <ReadinessBadge ready={health.ai_ready} label="Local AI" />
              </div>
              <p className="meta-row" style={{ margin: 0 }}>
                <span>Version: {health.version}</span>
                <span>Configured model: {health.model}</span>
              </p>
            </div>
          ) : (
            <p style={{ color: "var(--muted)", margin: 0 }}>
              {loading ? "Checking local readiness..." : "Readiness endpoint unavailable."}
            </p>
          )}
        </section>

        <section className="card" aria-label="Connection-independent architecture">
          <h2 style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <Snowflake size={20} aria-hidden="true" />
            Trust &amp; Access Pipeline
          </h2>
          <p style={{ marginTop: 0, fontSize: 14, color: "var(--muted)" }}>
            Packages are verified with Ed25519 + SHA-256 against the local trust registry, authorized per resource by AWS Cedar on the backend, and queried offline via SQLite FTS5 + local Gemma.
          </p>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button type="button" className="btn btn-primary" onClick={() => onNavigate("library")}>
              Open Library
            </button>
            <button type="button" className="btn btn-secondary" onClick={() => onNavigate("ask")}>
              Ask Evidence
            </button>
            {user.role === "reviewer" && (
              <>
                <button type="button" className="btn btn-secondary" onClick={() => onNavigate("import")}>
                  Import Pack
                </button>
                <button type="button" className="btn btn-secondary" onClick={() => onNavigate("audit")}>
                  Audit Log
                </button>
              </>
            )}
          </div>
        </section>
      </div>

      <section className="card" aria-label="Authorized active packs">
        <h2>Authorized Current Packs</h2>
        {packs === null ? (
          <p style={{ color: "var(--muted)", margin: 0 }}>
            {loading ? "Loading packs..." : "Pack listing unavailable until backend integration endpoints are enabled."}
          </p>
        ) : packs.length === 0 ? (
          <p style={{ color: "var(--muted)", margin: 0 }}>
            No active authorized packages are currently installed.
          </p>
        ) : (
          <div className="grid-2">
            {packs.map((pack) => (
              <article key={pack.id} className="card" style={{ marginBottom: 0 }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                  <strong>{pack.title}</strong>
                  <span className="badge badge-neutral">v{pack.version}</span>
                </div>
                <p className="meta-row" style={{ margin: "8px 0 0" }}>
                  <span>Publisher: {pack.publisher}</span>
                  <span>Access: {pack.access}</span>
                  <span>Docs: {pack.doc_count}</span>
                </p>
              </article>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

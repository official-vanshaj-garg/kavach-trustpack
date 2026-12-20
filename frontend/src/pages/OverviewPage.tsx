import { useEffect, useState } from "react";
import { ArrowRight, Backpack, BookOpen, ChevronRight, RefreshCw, Search, ShieldCheck, Snowflake } from "lucide-react";
import { fetchHealth } from "../api/auth";
import { ApiError, StaleSessionError } from "../api/client";
import { listPacks } from "../api/packs";
import { EmptyState } from "../components/EmptyState";
import { ErrorState } from "../components/ErrorState";
import { LoadingState } from "../components/LoadingState";
import { demoProfile } from "../components/Profile";
import { formatDate, PackIcon } from "../components/PackCard";
import { type PackRef, winterPack } from "../components/currentSource";
import { SourceAction } from "../components/SourceAction";
import { WinterReference } from "../components/WinterReference";
import type { WorkspaceTab } from "../components/Sidebar";
import type { HealthData, PackSummary, UserInfo } from "../types/api";

interface OverviewPageProps {
  user: UserInfo;
  reviewed: PackRef[];
  onReviewed: (ref: PackRef, visible: PackSummary[]) => void;
  onHealthUpdate: (health: HealthData | null) => void;
  onNavigate: (tab: WorkspaceTab) => void;
}

export function OverviewPage({ user, onHealthUpdate, onNavigate, reviewed, onReviewed }: OverviewPageProps) {
  const [healthErr, setHealthErr] = useState<{ code: string; message: string; requestId?: string | null } | null>(null);
  const [packs, setPacks] = useState<PackSummary[] | null>(null);
  const [packsErr, setPacksErr] = useState<{ code: string; message: string; requestId?: string | null } | null>(null);
  const [revision, setRevision] = useState(0);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    function resume() {
      if (!document.hidden) setRevision(n => n + 1);
    }
    document.addEventListener("visibilitychange", resume);
    return () => {
      controller.abort();
      document.removeEventListener("visibilitychange", resume);
    };

    async function load(signal: AbortSignal) {
      setLoading(true);
      onHealthUpdate(null);
      setPacks(null);
      setHealthErr(null);
      setPacksErr(null);

      const [hRes, pRes] = await Promise.allSettled([fetchHealth(signal), listPacks(signal)]);
      if (signal.aborted) {
        return;
      }

      if (hRes.status === "fulfilled") {
        onHealthUpdate(hRes.value);
      } else if (!(hRes.reason instanceof StaleSessionError)) {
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

      setLoading(false);
    }
  }, [onHealthUpdate, revision]);

  const profile = demoProfile(user);
  const winter = packs && winterPack(packs);
  const missing = packs && reviewed.filter(ref =>
    !packs.some(pack => pack.id === ref.packId && pack.version === ref.version));
  return (
    <div className="home">
      <section className="welcome">
        <div className="eyebrow"><Snowflake size={17} aria-hidden="true" /> Winter preparedness</div>
        <h1>Jai Hind! {profile && <span className="welcome-alias">{profile.name}</span>}</h1>
        <p>When connectivity disappears, trust shouldn’t.</p>
        <button type="button" className="lens-entry" onClick={() => onNavigate("trust")}>
          <ShieldCheck size={17} />Explore TrustLens<ArrowRight size={15} />
        </button>
      </section>
      <nav className="shortcuts" aria-label="Quick access">
        {([
          ["kit", Backpack, "My Readiness", "Check your winter essentials"],
          ["library", BookOpen, "Field Guide", "Browse verified documents"],
          ["ask", Search, "Find Guidance", "Search by question"],
        ] as const).map(([tab, Icon, label, description]) => (
          <button type="button" key={tab} onClick={() => onNavigate(tab)} className="card shortcut">
            <span className="tool-icon"><Icon size={24} aria-hidden="true" /></span>
            <span><strong>{label}</strong><small>{description}</small></span>
            <ArrowRight size={19} aria-hidden="true" />
          </button>
        ))}
      </nav>

      {winter && <WinterReference pack={winter} />}
      <section aria-label="Knowledge Watch">
        <div className="spread section-heading">
          <h2>Knowledge Watch</h2>
          <button type="button" className="link" onClick={() => onNavigate("library")}>
            Open Field Guide <ArrowRight size={16} aria-hidden="true" />
          </button>
        </div>
        {missing && missing.length > 0 && <div className="alert alert-warning watch-change" role="status">
          {missing.length === 1 ? "You reviewed version " + missing[0].version + ". It’s no longer listed."
            : "Some versions you reviewed are no longer listed."} Choose a current guide below.
        </div>}
        <div className="card collection-list">
          {loading ? <LoadingState message="Checking available collections…" /> : packsErr ? (
            <ErrorState {...packsErr} />
          ) : packs?.length ? packs.map(pack => (
            <div className="collection" key={pack.id}>
              <PackIcon pack={pack} />
              <div>
                <h3>{pack.title}</h3>
                <p className="sub">v{pack.version} · {pack.doc_count} {pack.doc_count === 1 ? "document" : "documents"} · {pack.access === "public" ? "Public" : "Reviewer only"}</p>
              </div>
              <small>Expires {formatDate(pack.expires_at)}</small>
              <SourceAction target={{ packId: pack.id, version: pack.version }}
                onReviewed={ref => { onReviewed(ref, packs); setRevision(n => n + 1); }}>
                {reviewed.some(ref => ref.packId === pack.id && ref.version === pack.version)
                  ? "Reviewed · Open" : "Review v" + pack.version}<ChevronRight size={16} />
              </SourceAction>
            </div>
          )) : (
            <div className="no-packs">
              <EmptyState message={user.role === "reviewer" ? "Install a signed TrustPack to start your Field Guide." : "No collections are available to your account yet."} />
              {user.role === "reviewer" && (
                <button type="button" className="link" onClick={() => onNavigate("import")}>Manage Updates <ChevronRight size={16} /></button>
              )}
            </div>
          )}
        </div>
      </section>
      {healthErr && <ErrorState {...healthErr} />}
      <div className="home-footer">
        <span>{profile && "Fictional demo profile · "}Reviews last for this session</span>
        <button className="link" type="button" disabled={loading} onClick={() => setRevision(n => n + 1)}>
          <RefreshCw size={15} aria-hidden="true" />Refresh status
        </button>
      </div>
    </div>
  );
}

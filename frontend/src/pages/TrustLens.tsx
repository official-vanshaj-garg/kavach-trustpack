import { useEffect, useState } from "react";
import { ArrowRight, BookOpenCheck, ChevronRight, FileKey2, Fingerprint, Layers, Laptop,
  RefreshCw, ShieldCheck, UserCheck } from "lucide-react";
import { fetchHealth } from "../api/auth";
import { listPacks } from "../api/packs";
import { winterPack } from "../components/currentSource";
import { formatDate } from "../components/PackCard";
import { About } from "../components/Profile";
import type { WorkspaceTab } from "../components/Sidebar";
import { SourceAction } from "../components/SourceAction";
import { ReadinessBadge } from "../components/StatusBadge";
import type { HealthData, PackSummary, UserInfo } from "../types/api";

const topics = [
  { key: "device", icon: Laptop, name: "On this laptop", technology: "Local-first architecture",
    title: "What works without internet?",
    text: "Once installed, your library, search and sign-in run on this laptop. You can read installed guidance without a connection. External source links need internet." },
  { key: "access", icon: UserCheck, name: "Your access", technology: "AWS Cedar",
    title: "Why can’t everyone see the same guides?",
    text: "The local service checks your account and the rules for each collection. A reader can open eligible public guides. Only reviewers can install updates and inspect activity." },
  { key: "signer", icon: FileKey2, name: "Publisher", technology: "Ed25519 signatures",
    title: "Who signed this guide?",
    text: "KAVACH checks the package signature against a separately trusted publisher key. It also checks what that publisher may issue. A valid signature confirms origin. It cannot establish factual accuracy." },
  { key: "integrity", icon: Fingerprint, name: "Document integrity", technology: "SHA-256",
    title: "Has the text changed?",
    text: "Each signed document carries a fingerprint of its text. KAVACH checks the text against that fingerprint. Expand a document fingerprint in the passport to inspect its value." },
  { key: "version", icon: Layers, name: "Current version", technology: "Version protection",
    title: "Which edition should I use?",
    text: "An older package cannot replace a newer one. KAVACH checks the current version, expiry and publisher trust before returning documents. Knowledge Watch helps you review changes." },
  { key: "evidence", icon: BookOpenCheck, name: "Source receipts", technology: "Authorized local retrieval",
    title: "Where did this guidance come from?",
    text: "Search finds passages in guides you can open. Each receipt points to a signed document and the exact character range. The example looks up “layers” in the winter guide." },
] as const;

interface Props {
  user: UserInfo;
  onNavigate: (tab: WorkspaceTab) => void;
  onHealthUpdate: (health: HealthData | null) => void;
}

export function TrustLens({ user, onNavigate, onHealthUpdate }: Props) {
  const [active, choose] = useState<typeof topics[number]>(topics[0]);
  const [health, setHealth] = useState<HealthData | null>(null);
  const [packs, setPacks] = useState<PackSummary[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [revision, refresh] = useState(0);
  const { key, icon: Icon } = active;
  const reviewer = user.role === "reviewer";
  const winter = packs && winterPack(packs);
  const pack = winter || packs?.[0];

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    setLoading(true);
    setPacks(null);
    setHealth(null);
    onHealthUpdate(null);
    Promise.allSettled([fetchHealth(signal), listPacks(signal)]).then(([services, current]) => {
      if (signal.aborted) return;
      if (services.status === "fulfilled") {
        setHealth(services.value);
        onHealthUpdate(services.value);
      }
      if (current.status === "fulfilled") setPacks(current.value.packs);
      setLoading(false);
    });
    function resume() {
      if (!document.hidden) refresh(n => n + 1);
    }
    document.addEventListener("visibilitychange", resume);
    return () => {
      controller.abort();
      document.removeEventListener("visibilitychange", resume);
    };
  }, [onHealthUpdate, revision]);

  function navigate(tab: WorkspaceTab, label: string) {
    return <button type="button" className="link" onClick={() => onNavigate(tab)}>{label}<ArrowRight size={16} /></button>;
  }

  return <div className="page lens">
    <div className="page-header">
      <div><h1>TrustLens</h1><p>Follow a guide from its publisher to the passage you read.</p></div>
      <button type="button" className="btn btn-secondary" disabled={loading} onClick={() => refresh(n => n + 1)}>
        <RefreshCw size={16} />{loading ? "Checking…" : "Refresh checks"}
      </button>
    </div>
    <div className="lens-layout">
      <nav className="card lens-menu" aria-label="Explore TrustLens">
        {topics.map(topic => <button key={topic.key} type="button" aria-pressed={topic.key === key}
          onClick={() => choose(topic)}>
          <topic.icon size={19} aria-hidden="true" />{topic.name}<ChevronRight size={16} aria-hidden="true" />
        </button>)}
      </nav>
      <article className="card lens-panel" key={key} aria-labelledby="lens-heading" aria-live="polite">
        <div className="lens-explain">
          <div className="eyebrow"><Icon size={19} aria-hidden="true" />{active.technology}</div>
          <h2 id="lens-heading">{active.title}</h2>
          <p>{active.text}</p>
        </div>
        <div className="lens-proof">
          <div className="eyebrow"><ShieldCheck size={17} aria-hidden="true" />{key === "device" ? "Local service check" : "Your current library"}</div>
          {loading ? <p role="status">Checking local services and collection access…</p> : key === "device" ? <>
            {health ? <>
              <div className="check-pair">
                <ReadinessBadge ready={health.db} label="Database" />
                <ReadinessBadge ready={health.cedar_ready} label="AWS Cedar" />
              </div>
              <p>KAVACH {health.version} · {health.ai_ready ? "Local model available" : "Sources only"}</p>
            </> : <p role="alert">Service status unavailable. Refresh to retry.</p>}
            <small>These checks report local services. They do not measure internet connectivity.</small>
            {navigate("library", "Browse local guides")}
          </> : <>
            {packs === null ? <p role="alert">Couldn’t confirm access. Refresh to retry.</p>
              : key === "access" ? <>
                <strong>{reviewer ? "Reviewer" : "Reader"} · {user.id}</strong>
                <p>{packs.length ? packs.map(p => p.title).join(" · ") : "No current collections available."}</p>
              </> : key === "evidence" ? (winter ?
                <SourceAction className="btn btn-secondary" receipt target={{ packId: winter.id, version: winter.version, docId: "layers" }}>
                  See the warm layers receipt <ArrowRight size={16} />
                </SourceAction> : <p>The winter example is unavailable for this account.</p>)
              : pack ? <>
                <strong>{pack.title} · v{pack.version}</strong>
                <p>{pack.publisher} · Expires {formatDate(pack.expires_at)} UTC</p>
                <SourceAction className="btn btn-secondary" target={{ packId: pack.id, version: pack.version }}>
                  Open Knowledge Passport <ArrowRight size={16} />
                </SourceAction>
              </> : <p>No current collection to inspect.</p>}
            {key === "access" && (reviewer ? navigate("audit", "Inspect Activity History") : navigate("library", "See accessible guides"))}
            {key === "evidence" && navigate("ask", "Find your own guidance")}
            {key === "version" && navigate("overview", "Open Knowledge Watch")}
            {["integrity", "signer", "version"].includes(key) && reviewer && navigate("import", "Check a signed update")}
            {["signer", "integrity"].includes(key) && !reviewer && navigate("library", "Browse all guides")}
          </>}
        </div>
      </article>
    </div>
    <section className="card technology">
      <h2>Technology behind KAVACH</h2>
      <p>Local-first operation · AWS Cedar access rules · Ed25519 signatures · SHA-256 document checks · Authorized local retrieval</p>
      <About />
    </section>
  </div>;
}

import { FormEvent, useEffect, useState } from "react";
import { AlertCircle, BookOpen, Search, Snowflake } from "lucide-react";
import { ApiError, api } from "../api/client";
import { SourceDrawer } from "../components/SourceDrawer";
import type { Evidence, PackSummary, SignedDocument } from "../types/api";

export function LibraryPage() {
  const [packs, setPacks] = useState<PackSummary[]>([]);
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<Evidence[] | null>(null);
  const [selectedEvidence, setSelectedEvidence] = useState<Evidence | null>(null);
  const [packDocs, setPackDocs] = useState<{ packId: number; version: number; documents: SignedDocument[] } | null>(null);
  const [loading, setLoading] = useState(true);
  const [searching, setSearching] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError(null);
      try {
        const res = await api.listPacks();
        if (active) {
          setPacks(res.packs);
        }
      } catch (err) {
        if (active) {
          setError(err instanceof ApiError ? `${err.code}: ${err.message}` : "Failed to load packs.");
        }
      } finally {
        if (active) {
          setLoading(false);
        }
      }
    }
    void load();
    return () => {
      active = false;
    };
  }, []);

  async function handleSearch(e: FormEvent) {
    e.preventDefault();
    if (!query.trim() || searching) {
      return;
    }
    setSearching(true);
    setError(null);
    try {
      const res = await api.search(query.trim());
      setHits(res.hits);
    } catch (err) {
      setError(err instanceof ApiError ? `${err.code}: ${err.message}` : "Search failed.");
    } finally {
      setSearching(false);
    }
  }

  async function openPackDocs(packId: number) {
    setError(null);
    try {
      const res = await api.getPackDocuments(packId);
      setPackDocs({ packId: res.pack_id, version: res.version, documents: res.documents });
    } catch (err) {
      setError(err instanceof ApiError ? `${err.code}: ${err.message}` : "Failed to open package.");
    }
  }

  return (
    <div>
      <div className="page-header">
        <h1>Authorized Knowledge Library</h1>
        <p>Browse current, verified packages and search authorized passages offline via SQLite FTS5.</p>
      </div>

      {error && (
        <div className="alert alert-error" role="alert">
          <AlertCircle size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
          <span>{error}</span>
        </div>
      )}

      <section className="card">
        <form onSubmit={handleSearch} style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
          <label htmlFor="library-search" className="field" style={{ flex: 1, marginBottom: 0 }}>
            <span className="meta-row" style={{ marginBottom: 4 }}>Search verified documents</span>
            <input
              id="library-search"
              className="input"
              type="text"
              placeholder="e.g. cold wave, warm layers, spare battery"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              maxLength={500}
              disabled={searching}
            />
          </label>
          <button type="submit" className="btn btn-primary" style={{ alignSelf: "flex-end" }} disabled={searching || !query.trim()}>
            <Search size={18} aria-hidden="true" />
            {searching ? "Searching..." : "Search"}
          </button>
        </form>
      </section>

      {hits !== null && (
        <section className="card" aria-label="Search hits">
          <h2>Search Results ({hits.length})</h2>
          {hits.length === 0 ? (
            <p style={{ color: "var(--muted)", margin: 0 }}>No matching authorized passages found.</p>
          ) : (
            <div style={{ display: "grid", gap: 12 }}>
              {hits.map((hit) => (
                <article key={hit.citation_id} className="card" style={{ marginBottom: 0 }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                    <strong>{hit.citation_id} — {hit.title}</strong>
                    <button type="button" className="btn btn-secondary" onClick={() => setSelectedEvidence(hit)}>
                      <BookOpen size={16} aria-hidden="true" />
                      Inspect source
                    </button>
                  </div>
                  <p className="meta-row" style={{ margin: "6px 0" }}>
                    <span>v{hit.version}</span>
                    <span>{hit.source_name}</span>
                    <span>{hit.source_section}</span>
                  </p>
                  <div className="quote-box" style={{ marginBottom: 0 }}>{hit.excerpt}</div>
                </article>
              ))}
            </div>
          )}
        </section>
      )}

      <section className="card" aria-label="Current packages">
        <h2>Current Packages</h2>
        {loading ? (
          <p style={{ color: "var(--muted)", margin: 0 }}>Loading authorized packages...</p>
        ) : packs.length === 0 ? (
          <p style={{ color: "var(--muted)", margin: 0 }}>No authorized current packages available.</p>
        ) : (
          <div className="grid-2">
            {packs.map((pack) => (
              <article key={pack.id} className="card" style={{ marginBottom: 0 }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                  <strong style={{ display: "flex", alignItems: "center", gap: 6 }}>
                    <Snowflake size={16} aria-hidden="true" />
                    {pack.title}
                  </strong>
                  <span className="badge badge-accepted">v{pack.version}</span>
                </div>
                <p className="meta-row" style={{ margin: "8px 0 12px" }}>
                  <span>Demo publisher: {pack.publisher}</span>
                  <span>Access: {pack.access}</span>
                  <span>Docs: {pack.doc_count}</span>
                  <span>Expires: {pack.expires_at}</span>
                </p>
                <button type="button" className="btn btn-secondary" onClick={() => void openPackDocs(pack.id)}>
                  <BookOpen size={16} aria-hidden="true" />
                  Read documents
                </button>
              </article>
            ))}
          </div>
        )}
      </section>

      <SourceDrawer
        evidence={selectedEvidence}
        packDocs={packDocs}
        onClose={() => {
          setSelectedEvidence(null);
          setPackDocs(null);
        }}
      />
    </div>
  );
}

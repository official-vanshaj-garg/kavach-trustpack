import { FormEvent, useEffect, useRef, useState } from "react";
import { Search, X } from "lucide-react";
import { ApiError, StaleSessionError } from "../api/client";
import { getPackDocuments, listPacks } from "../api/packs";
import { searchEvidence } from "../api/search";
import { EmptyState } from "../components/EmptyState";
import { ErrorState } from "../components/ErrorState";
import { EvidenceCard } from "../components/EvidenceCard";
import { LoadingState } from "../components/LoadingState";
import { PackCard } from "../components/PackCard";
import { SourceDrawer } from "../components/SourceDrawer";
import type { Evidence, PackSummary, SignedDocument } from "../types/api";

export function LibraryPage() {
  const [packs, setPacks] = useState<PackSummary[]>([]);
  const [selectedPackId, setSelectedPackId] = useState<string>("");
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<Evidence[] | null>(null);
  const [selectedEvidence, setSelectedEvidence] = useState<Evidence | null>(null);
  const [packDocs, setPackDocs] = useState<{ packId: number; version: number; documents: SignedDocument[] } | null>(null);
  const [loading, setLoading] = useState(true);
  const [searching, setSearching] = useState(false);
  const [error, setError] = useState<{ code: string; message: string; requestId?: string | null } | null>(null);
  const docAbortRef = useRef<AbortController | null>(null);
  const docSeqRef = useRef(0);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    listPacks(controller.signal)
      .then((res) => setPacks(res.packs))
      .catch((err) => {
        if (controller.signal.aborted || err instanceof StaleSessionError) {
          return;
        }
        setPacks([]);
        setError(
          err instanceof ApiError
            ? { code: err.code, message: err.message, requestId: err.requestId }
            : { code: "LOAD_FAILED", message: "Failed to load authorized packages." },
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      });
    return () => {
      controller.abort();
      docAbortRef.current?.abort();
    };
  }, []);

  async function handleSearch(e: FormEvent) {
    e.preventDefault();
    if (!query.trim() || searching) {
      return;
    }
    setSearching(true);
    setError(null);
    setHits(null);
    setSelectedEvidence(null);
    setPackDocs(null);
    try {
      const packId = selectedPackId ? Number(selectedPackId) : undefined;
      const res = await searchEvidence(query.trim(), packId);
      setHits(res.hits);
    } catch (err) {
      if (err instanceof StaleSessionError) {
        return;
      }
      setHits(null);
      setSelectedEvidence(null);
      setPackDocs(null);
      if (err instanceof ApiError && (err.status === 403 || err.status === 404 || err.status === 409)) {
        setPacks((prev) => (selectedPackId ? prev.filter((p) => String(p.id) !== selectedPackId) : prev));
      }
      setError(
        err instanceof ApiError
          ? { code: err.code, message: err.message, requestId: err.requestId }
          : { code: "SEARCH_FAILED", message: "Search failed." },
      );
    } finally {
      setSearching(false);
    }
  }

  function handleClearSearch() {
    setQuery("");
    setHits(null);
    setSelectedEvidence(null);
    setError(null);
  }

  async function openPackDocs(packId: number) {
    docAbortRef.current?.abort();
    const controller = new AbortController();
    docAbortRef.current = controller;
    const seq = ++docSeqRef.current;

    setError(null);
    setSelectedEvidence(null);
    setPackDocs(null);
    try {
      const res = await getPackDocuments(packId, controller.signal);
      if (seq !== docSeqRef.current || controller.signal.aborted) {
        return;
      }
      setPackDocs({ packId: res.pack_id, version: res.version, documents: res.documents });
    } catch (err) {
      if (seq !== docSeqRef.current || controller.signal.aborted || err instanceof StaleSessionError) {
        return;
      }
      setPackDocs(null);
      setError(
        err instanceof ApiError
          ? { code: err.code, message: err.message, requestId: err.requestId }
          : { code: "DOCUMENTS_FAILED", message: "Unable to open package documents." },
      );
    }
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h1>Authorized Knowledge Library</h1>
          <p>Browse current verified packages and search authorized passages offline via SQLite FTS5.</p>
        </div>
      </div>

      {error && <ErrorState code={error.code} message={error.message} requestId={error.requestId} />}

      <section className="card">
        <form onSubmit={handleSearch} style={{ display: "grid", gap: 12 }}>
          <div className="grid-2">
            <div className="field" style={{ marginBottom: 0 }}>
              <label htmlFor="library-search">Search verified passages</label>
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
            </div>
            <div className="field" style={{ marginBottom: 0 }}>
              <label htmlFor="library-pack-filter">Filter by package (optional)</label>
              <select
                id="library-pack-filter"
                className="select"
                value={selectedPackId}
                onChange={(e) => {
                  setSelectedPackId(e.target.value);
                  setHits(null);
                  setSelectedEvidence(null);
                  setPackDocs(null);
                }}
                disabled={searching}
              >
                <option value="">All authorized current packages</option>
                {packs.map((p) => (
                  <option key={p.id} value={String(p.id)}>
                    {p.title} (v{p.version} · {p.access})
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
            <button type="submit" className="btn btn-primary" disabled={searching || !query.trim()}>
              <Search size={16} aria-hidden="true" />
              {searching ? "Searching..." : "Search"}
            </button>
            {(query || hits !== null) && (
              <button type="button" className="btn btn-secondary" onClick={handleClearSearch} disabled={searching}>
                <X size={16} aria-hidden="true" />
                Clear search
              </button>
            )}
          </div>
        </form>
      </section>

      {searching && <LoadingState message="Searching authorized FTS5 chunks..." />}

      {hits !== null && !searching && (
        <section className="card" aria-label="Search results">
          <h2>Search Results ({hits.length})</h2>
          {hits.length === 0 ? (
            <EmptyState message="No matching authorized passages found." />
          ) : (
            <div style={{ display: "grid", gap: 12 }}>
              {hits.map((hit) => (
                <EvidenceCard key={hit.citation_id} evidence={hit} onInspect={setSelectedEvidence} />
              ))}
            </div>
          )}
        </section>
      )}

      <section className="card" aria-label="Current packages">
        <h2>Current Authorized Packages</h2>
        {loading ? (
          <LoadingState message="Loading authorized packages..." />
        ) : packs.length === 0 ? (
          <EmptyState message="No authorized current packages available." />
        ) : (
          <div className="grid-2">
            {packs.map((pack) => (
              <PackCard key={pack.id} pack={pack} onOpenDocuments={(id) => void openPackDocs(id)} />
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

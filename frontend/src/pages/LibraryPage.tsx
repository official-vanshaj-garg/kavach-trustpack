import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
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

  const listAbortRef = useRef<AbortController | null>(null);
  const listSeqRef = useRef(0);
  const searchAbortRef = useRef<AbortController | null>(null);
  const searchSeqRef = useRef(0);
  const docAbortRef = useRef<AbortController | null>(null);
  const docSeqRef = useRef(0);

  const refreshAuthorizedPacks = useCallback(async () => {
    listAbortRef.current?.abort();
    const controller = new AbortController();
    listAbortRef.current = controller;
    const seq = ++listSeqRef.current;

    setLoading(true);
    try {
      const res = await listPacks(controller.signal);
      if (seq !== listSeqRef.current || controller.signal.aborted) {
        return;
      }
      setPacks(res.packs);
      setSelectedPackId((prev) =>
        prev && !res.packs.some((p) => String(p.id) === prev) ? "" : prev,
      );
    } catch (err) {
      if (seq !== listSeqRef.current || controller.signal.aborted || err instanceof StaleSessionError) {
        return;
      }
      setPacks([]);
      setError((prev) =>
        prev ??
        (err instanceof ApiError
          ? { code: err.code, message: err.message, requestId: err.requestId }
          : { code: "LOAD_FAILED", message: "Failed to load authorized packages." }),
      );
    } finally {
      if (seq === listSeqRef.current && !controller.signal.aborted) {
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    void refreshAuthorizedPacks();
    return () => {
      listAbortRef.current?.abort();
      searchAbortRef.current?.abort();
      docAbortRef.current?.abort();
    };
  }, [refreshAuthorizedPacks]);

  function clearStaleProtectedState() {
    searchAbortRef.current?.abort();
    docAbortRef.current?.abort();
    searchSeqRef.current += 1;
    docSeqRef.current += 1;
    setSearching(false);
    setHits(null);
    setSelectedEvidence(null);
    setPackDocs(null);
  }

  async function handleSearch(e: FormEvent) {
    e.preventDefault();
    if (!query.trim() || searching) {
      return;
    }
    searchAbortRef.current?.abort();
    docAbortRef.current?.abort();
    docSeqRef.current += 1;
    const controller = new AbortController();
    searchAbortRef.current = controller;
    const seq = ++searchSeqRef.current;

    setSearching(true);
    setError(null);
    setHits(null);
    setSelectedEvidence(null);
    setPackDocs(null);
    try {
      const packId = selectedPackId ? Number(selectedPackId) : undefined;
      const res = await searchEvidence(query.trim(), packId, controller.signal);
      if (seq !== searchSeqRef.current || controller.signal.aborted) {
        return;
      }
      setHits(res.hits);
    } catch (err) {
      if (seq !== searchSeqRef.current || controller.signal.aborted || err instanceof StaleSessionError) {
        return;
      }
      clearStaleProtectedState();
      if (err instanceof ApiError && (err.status === 403 || err.status === 404 || err.status === 409)) {
        if (selectedPackId) {
          setPacks((prev) => prev.filter((p) => String(p.id) !== selectedPackId));
          setSelectedPackId("");
        }
        void refreshAuthorizedPacks();
      }
      setError(
        err instanceof ApiError
          ? { code: err.code, message: err.message, requestId: err.requestId }
          : { code: "SEARCH_FAILED", message: "Search failed." },
      );
    } finally {
      if (seq === searchSeqRef.current && !controller.signal.aborted) {
        setSearching(false);
      }
    }
  }

  function handleClearSearch() {
    searchAbortRef.current?.abort();
    searchSeqRef.current += 1;
    setSearching(false);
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
      clearStaleProtectedState();
      if (err instanceof ApiError && (err.status === 403 || err.status === 404 || err.status === 409)) {
        setPacks((prev) => prev.filter((p) => p.id !== packId));
        setSelectedPackId((prev) => (prev === String(packId) ? "" : prev));
        void refreshAuthorizedPacks();
      }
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
                  clearStaleProtectedState();
                  setError(null);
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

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
  const [opening, setOpening] = useState(false);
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
    setOpening(false);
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

    setOpening(false);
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
        setPacks([]);
        setSelectedPackId("");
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
    setOpening(true);

    setError(null);
    setSelectedEvidence(null);
    setPackDocs(null);
    try {
      const res = await getPackDocuments(packId, controller.signal);
      if (seq !== docSeqRef.current || controller.signal.aborted) {
        return;
      }
      const pack = packs.find(p => p.id === packId);
      if (!pack || packId !== res.pack_id || pack.version !== res.version) {
        clearStaleProtectedState();
        setPacks([]);
        setError({ code: "RESULT_STALE", message: "This collection changed. Open the current version again." });
        void refreshAuthorizedPacks();
        return;
      }
      setPackDocs({ packId: res.pack_id, version: res.version, documents: res.documents });
    } catch (err) {
      if (seq !== docSeqRef.current || controller.signal.aborted || err instanceof StaleSessionError) {
        return;
      }
      clearStaleProtectedState();
      if (err instanceof ApiError && (err.status === 403 || err.status === 404 || err.status === 409)) {
        setPacks([]);
        setSelectedPackId((prev) => (prev === String(packId) ? "" : prev));
        void refreshAuthorizedPacks();
      }
      setError(
        err instanceof ApiError
          ? { code: err.code, message: err.message, requestId: err.requestId }
          : { code: "DOCUMENTS_FAILED", message: "Unable to open package documents." },
      );
    } finally {
      if (seq === docSeqRef.current && !controller.signal.aborted) setOpening(false);
    }
  }

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>Field Guide</h1>
          <p>Read the current documents available to your account.</p>
        </div>
      </div>

      {error && <ErrorState code={error.code} message={error.message} requestId={error.requestId} />}

      <section className="card">
        <form onSubmit={handleSearch} className="search-form">
          <div className="field">
            <label htmlFor="library-search">Search verified passages</label>
            <div className="input-wrap">
              <Search size={18} aria-hidden="true" />
              <input id="library-search" className="input" type="text" placeholder="Try “warm layers”"
                value={query} onChange={(e) => { setQuery(e.target.value); clearStaleProtectedState(); }}
                maxLength={500} disabled={searching} />
              {query && <button type="button" className="btn-icon" onClick={handleClearSearch}
                aria-label="Clear search" disabled={searching}><X size={17} /></button>}
            </div>
          </div>
          <div className="field">
            <label htmlFor="library-pack-filter">Collection</label>
            <select id="library-pack-filter" className="select" value={selectedPackId}
              onChange={(e) => {
                setSelectedPackId(e.target.value);
                clearStaleProtectedState();
                setError(null);
              }} disabled={searching}>
              <option value="">All collections</option>
              {packs.map((p) => <option key={p.id} value={String(p.id)}>{p.title} (v{p.version})</option>)}
            </select>
          </div>
          <button type="submit" className="btn btn-primary" disabled={searching || !query.trim()}>
            {searching ? "Searching…" : "Search"}
          </button>
        </form>
      </section>
      {opening && <LoadingState message="Checking current documents…" />}
      {searching && <LoadingState message="Searching authorized passages…" />}

      {hits !== null && !searching && (
        <section aria-label="Search results">
          <h2 className="section-heading">Search results ({hits.length})</h2>
          {hits.length === 0 ? (
            <EmptyState message="No matching authorized passages found." />
          ) : (
            <div>
              {hits.map((hit) => (
                <EvidenceCard key={hit.citation_id} evidence={hit} onInspect={(item) => {
                  docAbortRef.current?.abort();
                  setOpening(false);
                  setSelectedEvidence(item);
                }} />
              ))}
            </div>
          )}
        </section>
      )}

      <section className="collections" aria-label="Current packages">
        <h2>Current collections</h2>
        {loading ? (
          <LoadingState message="Loading authorized packages..." />
        ) : packs.length === 0 ? (
          <EmptyState message="No authorized current packages available." />
        ) : (
          <div className="grid-2">
            {packs.filter(pack => !selectedPackId || String(pack.id) === selectedPackId).map((pack) => (
              <PackCard key={pack.id} pack={pack} onOpenDocuments={(id) => void openPackDocs(id)} />
            ))}
          </div>
        )}
      </section>

      <SourceDrawer
        evidence={selectedEvidence}
        packDocs={packDocs}
        pack={packs.find(p => p.id === (packDocs?.packId ?? selectedEvidence?.pack_id))}
        onClose={() => {
          setSelectedEvidence(null);
          setPackDocs(null);
        }}
      />
    </div>
  );
}

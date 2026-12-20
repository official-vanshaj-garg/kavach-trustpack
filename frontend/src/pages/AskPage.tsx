import { FormEvent, useEffect, useRef, useState } from "react";
import { AlertCircle, Cpu, Send, Square } from "lucide-react";
import { askQuestion } from "../api/ask";
import { ApiError, StaleSessionError } from "../api/client";
import { listPacks } from "../api/packs";
import { ErrorState } from "../components/ErrorState";
import { EvidenceCard } from "../components/EvidenceCard";
import { LoadingState } from "../components/LoadingState";
import { SourceDrawer } from "../components/SourceDrawer";
import type { AskData, Evidence, HealthData, PackSummary } from "../types/api";

const EXAMPLE_PROMPTS = [
  "What should I prepare before a cold wave?",
  "Should I wear multiple clothing layers?",
  "Which item was added to the fictional v2 checklist?",
  "Why store water when pipes might freeze?",
];

export function AskPage({ health }: { health: HealthData | null }) {
  const [packs, setPacks] = useState<PackSummary[]>([]);
  const [selectedPackId, setSelectedPackId] = useState<string>("");
  const [question, setQuestion] = useState("");
  const [pending, setPending] = useState(false);
  const [result, setResult] = useState<AskData | null>(null);
  const [error, setError] = useState<{ code: string; message: string; requestId?: string | null } | null>(null);
  const [drawerEvidence, setDrawerEvidence] = useState<Evidence | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    listPacks(controller.signal)
      .then((res) => setPacks(res.packs))
      .catch(() => {
        // Ask submission handles unavailable backend directly.
      });
    return () => {
      controller.abort();
      abortRef.current?.abort();
    };
  }, []);

  async function handleAsk(e: FormEvent) {
    e.preventDefault();
    if (!question.trim() || pending) {
      return;
    }
    if (Array.from(question).length > 500) {
      setError({ code: "INVALID_REQUEST", message: "Question must be at most 500 Unicode characters." });
      return;
    }
    const controller = new AbortController();
    abortRef.current = controller;
    setPending(true);
    setError(null);
    setResult(null);
    setDrawerEvidence(null);
    try {
      const packId = selectedPackId ? Number(selectedPackId) : undefined;
      const data = await askQuestion(question.trim(), packId, controller.signal);
      setResult(data);
    } catch (err) {
      if (err instanceof StaleSessionError) {
        return;
      }
      setResult(null);
      setDrawerEvidence(null);
      if (err instanceof ApiError && (err.status === 403 || err.status === 404 || err.status === 409)) {
        if (selectedPackId) {
          setPacks((prev) => prev.filter((p) => String(p.id) !== selectedPackId));
          setSelectedPackId("");
        }
        listPacks().then((res) => setPacks(res.packs)).catch(() => {});
      }
      if (err instanceof ApiError) {
        setError({ code: err.code, message: err.message, requestId: err.requestId });
      } else {
        setError({ code: "ASK_FAILED", message: "Unable to complete question." });
      }
    } finally {
      abortRef.current = null;
      setPending(false);
    }
  }

  function handleCancel() {
    abortRef.current?.abort();
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h1>Ask KAVACH</h1>
          <p>
            Evidence-linked offline assistance over authorized packages. Authoritative answers are composed strictly from verified excerpts.
          </p>
        </div>
        <span className={`badge ${health?.ai_ready ? "badge-accepted" : "badge-review"}`}>
          <Cpu size={14} aria-hidden="true" />
          {health ? (health.ai_ready ? `Local AI ready (${health.model})` : `Source-only fallback (${health.model} unavailable)`) : "Local AI status unknown"}
        </span>
      </div>

      <section className="card">
        <div className="chip-row" aria-label="Supported demonstration questions">
          {EXAMPLE_PROMPTS.map((prompt) => (
            <button
              key={prompt}
              type="button"
              className="chip"
              onClick={() => setQuestion(prompt)}
              disabled={pending}
            >
              {prompt}
            </button>
          ))}
        </div>

        <form onSubmit={handleAsk}>
          <div className="field">
            <label htmlFor="ask-pack-filter">Scope (optional)</label>
            <select
              id="ask-pack-filter"
              className="select"
              value={selectedPackId}
              onChange={(e) => {
                setSelectedPackId(e.target.value);
                setResult(null);
                setDrawerEvidence(null);
              }}
              disabled={pending}
            >
              <option value="">All authorized current packages</option>
              {packs.map((p) => (
                <option key={p.id} value={String(p.id)}>
                  {p.title} (v{p.version} · {p.access})
                </option>
              ))}
            </select>
          </div>

          <div className="field">
            <label htmlFor="ask-question-input">Question (1–500 characters)</label>
            <textarea
              id="ask-question-input"
              className="textarea"
              rows={3}
              maxLength={500}
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="Ask about cold-wave preparedness or the fictional checklist..."
              disabled={pending}
              required
            />
          </div>

          <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
            <button type="submit" className="btn btn-primary" disabled={pending || !question.trim()}>
              <Send size={16} aria-hidden="true" />
              {pending ? "Evaluating authorized evidence..." : "Ask locally"}
            </button>
            {pending && (
              <button type="button" className="btn btn-secondary" onClick={handleCancel}>
                <Square size={14} aria-hidden="true" />
                Cancel wait
              </button>
            )}
          </div>
          {pending && (
            <p style={{ fontSize: 12, color: "var(--muted)", margin: "8px 0 0" }}>
              Cancelling stops waiting in the browser; any active local model generation finishes on the backend before freeing the slot.
            </p>
          )}
        </form>
      </section>

      {pending && <LoadingState message="Checking Cedar QueryPack authorization and retrieving local evidence..." />}

      {error && <ErrorState code={error.code} message={error.message} requestId={error.requestId} />}

      {result && (
        <section className="card" aria-live="polite">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap", marginBottom: 12 }}>
            <span className="badge badge-neutral">
              <Cpu size={14} aria-hidden="true" />
              {result.model ? `Local model: ${result.model}` : "Source-only (no model output)"}
            </span>
            <span className="meta-row">Elapsed: {result.elapsed_ms} ms</span>
          </div>

          {result.mode === "no_evidence" && (
            <div className="alert alert-warning">
              <AlertCircle size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
              <span>
                No authorized supporting evidence found. Try a supported preparedness question or broaden the selected package scope.
              </span>
            </div>
          )}

          {result.mode === "sources" && (
            <div className="alert alert-warning">
              <AlertCircle size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
              <span>
                {result.model
                  ? "Insufficient support in the retrieved passages. Related verified sources are shown below."
                  : "AI answer unavailable. Verified sources only."}
              </span>
            </div>
          )}

          {result.mode === "ai" && (
            <div style={{ marginBottom: 16 }}>
              <h2>Verified Excerpt Answer</h2>
              <div className="quote-box">{result.answer}</div>
            </div>
          )}

          {result.citations.length > 0 && (
            <div>
              <h3>Supporting Sources ({result.citations.length})</h3>
              <div style={{ display: "grid", gap: 12 }}>
                {result.citations.map((c) => (
                  <EvidenceCard
                    key={c.citation_id}
                    evidence={c}
                    onInspect={setDrawerEvidence}
                    showExcerpt={result.mode !== "ai"}
                  />
                ))}
              </div>
            </div>
          )}
        </section>
      )}

      <SourceDrawer evidence={drawerEvidence} onClose={() => setDrawerEvidence(null)} />
    </div>
  );
}

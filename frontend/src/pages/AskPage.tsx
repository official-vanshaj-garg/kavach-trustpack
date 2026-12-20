import { FormEvent, useEffect, useRef, useState } from "react";
import { AlertCircle, BookOpen, CornerDownLeft, Search, Square } from "lucide-react";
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
      if (!controller.signal.aborted) setResult(data);
    } catch (err) {
      if (err instanceof StaleSessionError) {
        return;
      }
      setResult(null);
      setDrawerEvidence(null);
      if (err instanceof ApiError && (err.status === 403 || err.status === 404 || err.status === 409)) {
        if (selectedPackId) {
          setSelectedPackId("");
        }
        setPacks([]);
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

  function editQuestion(text: string) {
    setQuestion(text);
    setResult(null);
    setError(null);
    setDrawerEvidence(null);
  }

  return (
    <div className="page guidance">
      <div className="page-header">
        <div>
          <h1>Find Guidance</h1>
          <p>Ask about winter preparation and trace each passage to its source.</p>
        </div>
        {!result && health && !health.ai_ready && <span className="badge badge-neutral"><BookOpen size={15} />Sources only</span>}
      </div>
      <section className="card ask-form">
        <form onSubmit={handleAsk}>
          <div className="spread">
            <label htmlFor="ask-question-input">Your question</label>
            <span className="sub">{Array.from(question).length} / 500</span>
          </div>
          <textarea id="ask-question-input" className="textarea" rows={2} value={question}
            onChange={(e) => editQuestion(e.target.value)}
            placeholder="What was added to the fictional v2 checklist?" disabled={pending} required />
          <div className="ask-actions">
            <select id="ask-pack-filter" aria-label="Collection" className="select" value={selectedPackId}
              onChange={(e) => { setSelectedPackId(e.target.value); editQuestion(question); }} disabled={pending}>
              <option value="">All collections</option>
              {packs.map((p) => <option key={p.id} value={String(p.id)}>{p.title} (v{p.version})</option>)}
            </select>
            {pending && <button type="button" className="btn btn-secondary" onClick={handleCancel}>
              <Square size={14} />Cancel wait
            </button>}
            <button type="submit" className="btn btn-primary" disabled={pending || !question.trim()}>
              <Search size={17} />{pending ? "Searching…" : "Ask locally"}
            </button>
          </div>
        </form>
      </section>
      {pending && <LoadingState message="Checking access and finding passages on this device…" />}
      {error && <ErrorState {...error} />}
      {result && (
        <section className="results" aria-live="polite">
          {result.mode === "no_evidence" && (
            <div className="alert alert-warning"><AlertCircle size={18} />
              No authorized supporting evidence found. Try a different question or collection.
            </div>
          )}
          {result.mode === "sources" && (
            <div className={result.model ? "alert alert-warning" : "alert alert-info"}>
              <BookOpen size={18} />
              {result.model ? "Insufficient support in the retrieved passages. Related verified sources are shown below."
                : "AI answer unavailable. Verified sources only."}
            </div>
          )}
          {result.mode === "ai" && (
            <div className="card">
              <h2>Verified Excerpt Answer</h2>
              <div className="quote-box">{result.answer}</div>
            </div>
          )}
          {result.citations.length > 0 && (
            <div>
              <div className="spread section-heading">
                <h2>View sources ({result.citations.length})</h2>
                {result.model && <span className="sub">Local model: {result.model} · {result.elapsed_ms} ms</span>}
              </div>
              {result.citations.map(c => <EvidenceCard key={c.citation_id} evidence={c}
                onInspect={setDrawerEvidence} showExcerpt={result.mode !== "ai"} />)}
            </div>
          )}
        </section>
      )}
      {!pending && !result?.citations.length && (
        <section className="suggestions">
          <h2>Try a question</h2>
          {EXAMPLE_PROMPTS.map(prompt => (
            <button key={prompt} type="button" onClick={() => {
              editQuestion(prompt);
              document.getElementById("ask-question-input")?.focus();
            }}>{prompt}<CornerDownLeft size={16} aria-hidden="true" /></button>
          ))}
        </section>
      )}
      <SourceDrawer evidence={drawerEvidence} mode={result?.mode}
        pack={packs.find(p => p.id === drawerEvidence?.pack_id)} onClose={() => setDrawerEvidence(null)} />
    </div>
  );
}

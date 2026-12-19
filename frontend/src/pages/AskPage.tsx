import { FormEvent, useEffect, useState } from "react";
import { AlertCircle, BookOpen, Cpu, Send } from "lucide-react";
import { ApiError, api } from "../api/client";
import { SourceDrawer } from "../components/SourceDrawer";
import type { AskData, Evidence, PackSummary } from "../types/api";

const EXAMPLE_PROMPTS = [
  "What should we prepare before a cold wave?",
  "What does the fictional demo checklist say about a spare torch battery?",
  "How should we reduce exposure to cold wind?",
];

export function AskPage() {
  const [packs, setPacks] = useState<PackSummary[]>([]);
  const [selectedPackId, setSelectedPackId] = useState<string>("");
  const [question, setQuestion] = useState("");
  const [pending, setPending] = useState(false);
  const [result, setResult] = useState<AskData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [drawerEvidence, setDrawerEvidence] = useState<Evidence | null>(null);

  useEffect(() => {
    let active = true;
    api.listPacks()
      .then((res) => {
        if (active) {
          setPacks(res.packs);
        }
      })
      .catch(() => {
        // Handled cleanly on Ask submit if backend is unavailable.
      });
    return () => {
      active = false;
    };
  }, []);

  async function handleAsk(e: FormEvent) {
    e.preventDefault();
    if (!question.trim() || pending) {
      return;
    }
    setPending(true);
    setError(null);
    setResult(null);
    try {
      const packId = selectedPackId ? Number(selectedPackId) : undefined;
      const data = await api.ask(question.trim(), packId);
      setResult(data);
    } catch (err) {
      setError(err instanceof ApiError ? `${err.code}: ${err.message}` : "Unable to complete request.");
    } finally {
      setPending(false);
    }
  }

  return (
    <div>
      <div className="page-header">
        <h1>Ask Authorized Evidence</h1>
        <p>
          Questions run strictly offline over verified, authorized passages. The backend composes authoritative answers from exact excerpts.
        </p>
      </div>

      <section className="card">
        <div className="chip-row" aria-label="Example questions">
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
              onChange={(e) => setSelectedPackId(e.target.value)}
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
              placeholder="Ask about cold-wave preparedness or the fictional kit checklist..."
              disabled={pending}
              required
            />
          </div>

          <button type="submit" className="btn btn-primary" disabled={pending || !question.trim()}>
            <Send size={18} aria-hidden="true" />
            {pending ? "Evaluating authorized evidence..." : "Ask locally"}
          </button>
        </form>
      </section>

      {error && (
        <div className="alert alert-error" role="alert">
          <AlertCircle size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
          <span>{error}</span>
        </div>
      )}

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
              <span>No authorized evidence found for this question.</span>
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
            <div>
              <h2>Verified Excerpt Answer</h2>
              <div className="quote-box">{result.answer}</div>
            </div>
          )}

          {result.citations.length > 0 && (
            <div>
              <h3>Cited Sources ({result.citations.length})</h3>
              <div style={{ display: "grid", gap: 10 }}>
                {result.citations.map((c) => (
                  <article key={c.citation_id} className="check-row" style={{ alignItems: "flex-start" }}>
                    <div>
                      <strong>{c.citation_id} · {c.title}</strong>
                      <p className="meta-row" style={{ margin: "4px 0 0" }}>
                        <span>v{c.version}</span>
                        <span>{c.source_name}</span>
                        <span>{c.source_section}</span>
                      </p>
                    </div>
                    <button type="button" className="btn btn-secondary" onClick={() => setDrawerEvidence(c)}>
                      <BookOpen size={16} aria-hidden="true" />
                      Source
                    </button>
                  </article>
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

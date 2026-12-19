import { ChangeEvent, FormEvent, useState } from "react";
import { AlertCircle, CheckCircle2, FileUp, ShieldAlert } from "lucide-react";
import { ApiError, api } from "../api/client";
import { CheckStateBadge } from "../components/StatusBadge";
import type { CheckState, ImportData } from "../types/api";

const CHECK_LABELS: Array<[string, string]> = [
  ["signature", "Ed25519 signature & key trust"],
  ["scope", "Publisher, collection & access scope"],
  ["hashes", "Document SHA-256 integrity"],
  ["time", "Server UTC issue & expiry window"],
  ["version", "Monotonic high-water version check"],
  ["activation", "Atomic SQLite & FTS5 activation"],
];

export function ImportPage() {
  const [file, setFile] = useState<File | null>(null);
  const [pending, setPending] = useState(false);
  const [result, setResult] = useState<ImportData | null>(null);
  const [error, setError] = useState<{ code: string; message: string; checks?: Record<string, CheckState> } | null>(null);

  function handleFileChange(e: ChangeEvent<HTMLInputElement>) {
    const selected = e.target.files?.[0] ?? null;
    setFile(selected);
    setResult(null);
    setError(null);
  }

  async function handleImport(e: FormEvent) {
    e.preventDefault();
    if (!file || pending) {
      return;
    }
    setPending(true);
    setResult(null);
    setError(null);
    try {
      const data = await api.importPack(file);
      setResult(data);
    } catch (err) {
      if (err instanceof ApiError) {
        setError({ code: err.code, message: err.message, checks: err.checks });
      } else {
        setError({ code: "IMPORT_FAILED", message: "Package import failed." });
      }
    } finally {
      setPending(false);
    }
  }

  const displayedChecks = result?.checks ?? error?.checks;

  return (
    <div>
      <div className="page-header">
        <h1>Import TrustPack</h1>
        <p>
          Upload a signed <code>.kavach</code> package. AWS Cedar enforces <code>ImportPack</code> on the backend before package bytes are processed.
        </p>
      </div>

      <section className="card">
        <form onSubmit={handleImport}>
          <div className="field">
            <label htmlFor="kavach-file-input">Select signed .kavach file (max 1 MiB)</label>
            <input
              id="kavach-file-input"
              className="input"
              type="file"
              accept=".kavach,.json"
              onChange={handleFileChange}
              disabled={pending}
            />
          </div>

          {file && (
            <p className="meta-row" style={{ marginBottom: 16 }}>
              <span>Selected: <strong>{file.name}</strong></span>
              <span>Size: {(file.size / 1024).toFixed(1)} KiB ({file.size} bytes)</span>
            </p>
          )}

          <button type="submit" className="btn btn-primary" disabled={!file || pending}>
            <FileUp size={18} aria-hidden="true" />
            {pending ? "Verifying & importing..." : "Verify and import"}
          </button>
        </form>
      </section>

      {result && (
        <section className="card" aria-live="polite">
          <div className="alert alert-success">
            <CheckCircle2 size={20} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
            <div>
              <strong>{result.reason}:</strong> {result.pack.title} (v{result.pack.version}) — Demo publisher signature verified.
            </div>
          </div>
          <p className="meta-row" style={{ marginBottom: 16 }}>
            <span>Publisher: {result.pack.publisher}</span>
            <span>Access: {result.pack.access}</span>
            <span>Expires: {result.pack.expires_at}</span>
            <span>Documents: {result.pack.doc_count}</span>
          </p>
        </section>
      )}

      {error && (
        <section className="card" aria-live="assertive">
          <div className="alert alert-error">
            <ShieldAlert size={20} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
            <div>
              <strong>{error.code}:</strong> {error.message}
            </div>
          </div>
        </section>
      )}

      {displayedChecks && (
        <section className="card" aria-label="Verification check results">
          <h2 style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <AlertCircle size={18} aria-hidden="true" />
            Verification Checks
          </h2>
          <ul className="checks-list">
            {CHECK_LABELS.map(([key, label]) => {
              const state: CheckState = displayedChecks[key] ?? "not_evaluated";
              return (
                <li key={key} className="check-row">
                  <span>{label}</span>
                  <CheckStateBadge state={state} />
                </li>
              );
            })}
          </ul>
        </section>
      )}
    </div>
  );
}

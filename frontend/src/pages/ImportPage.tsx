import { ChangeEvent, FormEvent, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, FileUp, Trash2 } from "lucide-react";
import { ApiError, StaleSessionError } from "../api/client";
import { importPack, listPacks } from "../api/packs";
import { ErrorState } from "../components/ErrorState";
import { LoadingState } from "../components/LoadingState";
import { PackCard } from "../components/PackCard";
import { VerificationChecks } from "../components/VerificationChecks";
import type { CheckState, ImportData, PackSummary } from "../types/api";

const MAX_UPLOAD_BYTES = 1_048_576;

const ERROR_EXPLANATIONS: Record<string, string> = {
  MALFORMED_ENVELOPE: "The uploaded file is not a valid TrustPack v1 JSON envelope.",
  PAYLOAD_TOO_LARGE: "The upload or decoded payload exceeds the 1 MiB / 512 KiB limit.",
  UNKNOWN_KEY: "The signing key ID is not present in the local trusted publisher registry.",
  KEY_DISABLED: "The signing key has been disabled in the local trusted publisher registry.",
  BAD_SIGNATURE: "Ed25519 signature verification failed; this file may have been modified.",
  SCHEMA_INVALID: "The signed payload failed strict schema validation.",
  KEY_SCOPE_MISMATCH: "The signing key is not authorized for this publisher, collection, or access class.",
  HASH_MISMATCH: "One or more document SHA-256 hashes do not match the signed manifest.",
  FUTURE_ISSUE: "The package issue timestamp is too far ahead of the server UTC clock.",
  EXPIRED: "The package has expired according to the server UTC clock.",
  VERSION_ROLLBACK: "Older versions cannot replace or downgrade the installed high-water version.",
  VERSION_CONFLICT: "A different package digest is already installed for this version number.",
  POLICY_DENIED: "AWS Cedar denied ImportPack for the current user.",
  CEDAR_ERROR: "The AWS Cedar policy engine could not evaluate authorization (fail-closed).",
  STORAGE_ERROR: "Local SQLite storage or trust registry is unavailable.",
};

export function ImportPage() {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [pending, setPending] = useState(false);
  const [result, setResult] = useState<ImportData | null>(null);
  const [currentPacks, setCurrentPacks] = useState<PackSummary[] | null>(null);
  const [refreshWarning, setRefreshWarning] = useState<string | null>(null);
  const [error, setError] = useState<{
    code: string;
    message: string;
    requestId?: string | null;
    checks?: Record<string, CheckState>;
  } | null>(null);

  function clearSelection() {
    setFile(null);
    setResult(null);
    setError(null);
    setRefreshWarning(null);
    if (inputRef.current) {
      inputRef.current.value = "";
    }
  }

  function handleFileChange(e: ChangeEvent<HTMLInputElement>) {
    const selected = e.target.files?.[0] ?? null;
    setFile(selected);
    setResult(null);
    setError(null);
    setRefreshWarning(null);
  }

  async function refreshPacks() {
    try {
      const res = await listPacks();
      setCurrentPacks(res.packs);
      setRefreshWarning(null);
    } catch {
      setCurrentPacks(null);
      setRefreshWarning("Could not refresh the authorized package list after this operation.");
    }
  }

  async function handleImport(e: FormEvent) {
    e.preventDefault();
    if (!file || pending) {
      return;
    }
    setPending(true);
    setResult(null);
    setError(null);
    setCurrentPacks(null);
    setRefreshWarning(null);
    try {
      const data = await importPack(file);
      setResult(data);
      await refreshPacks();
    } catch (err) {
      if (err instanceof StaleSessionError) {
        return;
      }
      if (err instanceof ApiError) {
        setError({
          code: err.code,
          message: ERROR_EXPLANATIONS[err.code] ?? err.message,
          requestId: err.requestId,
          checks: err.checks,
        });
        await refreshPacks();
      } else {
        setError({ code: "IMPORT_FAILED", message: "Package import failed." });
      }
    } finally {
      setPending(false);
    }
  }

  const exceedsUxLimit = file ? file.size > MAX_UPLOAD_BYTES : false;
  const nonKavachExt = file ? !file.name.toLowerCase().endsWith(".kavach") : false;
  const displayedChecks = result?.checks ?? error?.checks;

  return (
    <div>
      <div className="page-header">
        <div>
          <h1>Import TrustPack</h1>
          <p>
            Select a signed <code>.kavach</code> package. Backend AWS Cedar evaluates <code>ImportPack</code> before upload bytes are verified.
          </p>
        </div>
      </div>

      <section className="card">
        <form onSubmit={handleImport}>
          <div className="field">
            <label htmlFor="kavach-file-input">Signed package file (.kavach, max 1 MiB)</label>
            <input
              ref={inputRef}
              id="kavach-file-input"
              className="input"
              type="file"
              accept=".kavach,.json"
              onChange={handleFileChange}
              disabled={pending}
            />
          </div>

          {file && (
            <div style={{ marginBottom: 16 }}>
              <p className="meta-row" style={{ margin: "0 0 8px" }}>
                <span>Selected: <strong>{file.name}</strong></span>
                <span>Size: {(file.size / 1024).toFixed(1)} KiB ({file.size} bytes)</span>
              </p>
              {exceedsUxLimit && (
                <div className="alert alert-warning" role="status">
                  <AlertTriangle size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                  <span>File exceeds the 1 MiB (1,048,576 bytes) upload bound and will be rejected by the server.</span>
                </div>
              )}
              {nonKavachExt && (
                <div className="alert alert-info" role="status">
                  <AlertTriangle size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                  <span>Expected a <code>.kavach</code> extension (UX check only; backend validates JSON envelope contents).</span>
                </div>
              )}
            </div>
          )}

          <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
            <button type="submit" className="btn btn-primary" disabled={!file || pending}>
              <FileUp size={18} aria-hidden="true" />
              {pending ? "Verifying & importing..." : "Verify and import"}
            </button>
            {file && (
              <button type="button" className="btn btn-secondary" onClick={clearSelection} disabled={pending}>
                <Trash2 size={16} aria-hidden="true" />
                Remove file
              </button>
            )}
          </div>
        </form>
      </section>

      {pending && <LoadingState message="Evaluating Cedar policy and verifying Ed25519 signature..." />}

      {result && (
        <section className="card" aria-live="polite">
          <div className="alert alert-success">
            <CheckCircle2 size={20} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
            <div>
              <strong>{result.reason}:</strong> {result.pack.title} (v{result.pack.version}) — Demo publisher signature verified.
            </div>
          </div>
          <PackCard pack={result.pack} />
        </section>
      )}

      {error && (
        <section className="card" aria-live="assertive">
          <ErrorState code={error.code} message={error.message} requestId={error.requestId} />
          <p style={{ margin: 0, fontSize: 14, color: "var(--muted)" }}>
            This package was <strong>not</strong> activated. The active knowledge corpus remains unchanged.
          </p>
        </section>
      )}

      {displayedChecks && <VerificationChecks checks={displayedChecks} />}

      {refreshWarning && (
        <div className="alert alert-warning" role="status">
          <AlertTriangle size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
          <span>{refreshWarning}</span>
        </div>
      )}

      {currentPacks && currentPacks.length > 0 && (
        <section className="card" aria-label="Refreshed active packages">
          <h2>Active Packages After Operation</h2>
          <div className="grid-2">
            {currentPacks.map((pack) => (
              <PackCard key={pack.id} pack={pack} />
            ))}
          </div>
        </section>
      )}
    </div>
  );
}

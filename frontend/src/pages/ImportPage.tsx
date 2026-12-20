import { ChangeEvent, FormEvent, useEffect, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, FileUp, ShieldCheck, Trash2, XCircle } from "lucide-react";
import { ApiError, StaleSessionError } from "../api/client";
import { importPack, listPacks } from "../api/packs";
import { LoadingState } from "../components/LoadingState";
import { PackIcon } from "../components/PackCard";
import { VerificationChecks } from "../components/VerificationChecks";
import type { CheckState, ImportData, PackSummary } from "../types/api";

const MAX_UPLOAD_BYTES = 1_048_576;

const ERROR_EXPLANATIONS: Record<string, string> = {
  MALFORMED_ENVELOPE: "The uploaded file is not a valid TrustPack v1 JSON envelope.",
  PAYLOAD_TOO_LARGE: "The upload or decoded payload exceeds the 1 MiB / 512 KiB limit.",
  UNKNOWN_KEY: "The signing key ID is not present in the local trusted publisher registry.",
  KEY_DISABLED: "The signing key has been disabled in the local trusted publisher registry.",
  BAD_SIGNATURE: "The signature does not match this file. It may have changed since signing. Get a fresh copy from the publisher.",
  SCHEMA_INVALID: "The signed payload failed strict schema validation.",
  KEY_SCOPE_MISMATCH: "The signing key is not authorized for this publisher, collection, or access class.",
  HASH_MISMATCH: "One or more document SHA-256 hashes do not match the signed manifest.",
  FUTURE_ISSUE: "The package issue timestamp is too far ahead of the server UTC clock.",
  EXPIRED: "The package has expired according to the server UTC clock.",
  VERSION_ROLLBACK: "A newer version was already installed. Keep the current version or choose a newer update.",
  VERSION_CONFLICT: "A different package digest is already installed for this version number.",
  POLICY_DENIED: "AWS Cedar denied ImportPack for the current user.",
  CEDAR_ERROR: "The AWS Cedar policy engine could not evaluate authorization.",
  STORAGE_ERROR: "Local SQLite storage or trust registry is unavailable.",
};

export function ImportPage() {
  const outcomeRef = useRef<HTMLElement>(null);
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

  useEffect(() => {
    if (!pending && (result || error) && window.matchMedia?.("(max-width: 760px)").matches) {
      outcomeRef.current?.scrollIntoView({ block: "nearest" });
    }
  }, [pending, result, error]);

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
    if (!file || pending || file.size > MAX_UPLOAD_BYTES) {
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

  const rejection = error && Object.hasOwn(ERROR_EXPLANATIONS, error.code) && !["STORAGE_ERROR", "CEDAR_ERROR"].includes(error.code);
  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>Manage Updates</h1>
          <p>Install a signed TrustPack from a trusted publisher.</p>
        </div>
      </div>
      <div className="updates">
        <section className="card uploader">
          <h2>Select knowledge package</h2>
          <form onSubmit={handleImport}>
            <label className="file-picker" htmlFor="kavach-file-input">
              <FileUp size={30} aria-hidden="true" />
              <strong>{file ? file.name : "Choose a file"}</strong>
              <span>Signed package file · .kavach · up to 1 MiB</span>
              {file && <span>{(file.size / 1024).toFixed(1)} KiB ({file.size} bytes)</span>}
              <input ref={inputRef} id="kavach-file-input" type="file" accept=".kavach,.json"
                onChange={handleFileChange} disabled={pending} />
            </label>
            {exceedsUxLimit && <div className="alert alert-warning" role="status">
              <AlertTriangle size={18} />File exceeds the 1 MiB upload limit. Select a smaller file.
            </div>}
            {nonKavachExt && <div className="alert alert-info" role="status">The usual TrustPack extension is .kavach.</div>}
            <div className="import-actions">
              <button type="submit" className="btn btn-primary" disabled={!file || exceedsUxLimit || pending}>
                <ShieldCheck size={18} aria-hidden="true" />{pending ? "Checking…" : "Verify and install"}
              </button>
              {file && <button type="button" className="btn-icon" aria-label="Remove file" title="Remove file"
                onClick={clearSelection} disabled={pending}><Trash2 size={18} /></button>}
            </div>
          </form>
          {currentPacks && currentPacks.length > 0 && (
            <div className="installed">
              <h3>Currently installed</h3>
              {currentPacks.map(pack => (
                <div className="installed-row" key={pack.id}>
                  <PackIcon pack={pack} />
                  <span>{pack.title}</span>
                  <strong>Version {pack.version}</strong>
                </div>
              ))}
            </div>
          )}
        </section>
        <section ref={outcomeRef} className="card outcome" aria-label="Update result" aria-live="polite">
          {pending && !result && !error && <LoadingState message="Checking access and verifying the package…" />}
          {!pending && !result && !error && (
            <div className="waiting">
              <ShieldCheck size={34} aria-hidden="true" /><h2>Verification results</h2>
              <p>Verify and install a file to see the publisher, integrity and version checks here.</p>
            </div>
          )}
          {result && (
            <div className="alert alert-success"><CheckCircle2 size={20} aria-hidden="true" />
              <div>
                <strong>{result.reason === "ACCEPTED" ? "Update installed" : "Already installed"}</strong>
                <p>{result.pack.title} · v{result.pack.version}</p>
                <details><summary>Technical details</summary><code>{result.reason}: {result.pack.publisher}</code></details>
              </div>
            </div>
          )}
          {error && (
            <div className="alert alert-error" role="alert"><XCircle size={20} />
              <div>
                <strong>{rejection ? "Update rejected" : "Installation could not be confirmed"}</strong>
                <p>{error.message}</p>
                {rejection && <p>The active knowledge corpus remains unchanged.</p>}
                <details><summary>Technical details</summary>
                  <code>{error.code}: {error.requestId ?? "No request ID returned"}</code>
                </details>
              </div>
            </div>
          )}
          {displayedChecks && <VerificationChecks checks={displayedChecks} />}
        </section>
      </div>
      {refreshWarning && <div className="alert alert-warning" role="status"><AlertTriangle size={18} />{refreshWarning}</div>}
    </div>
  );
}

# Planned System Architecture

> [!NOTE]
> **Status:** Planned (Stage 1.6 foundation review). No application components, database schemas, or API endpoints are implemented yet.

## 1. End-to-End Query & Assistance Flow

All user queries and assistance requests are designed to traverse the following local, loopback-only pipeline:

```text
React browser interface
  -> local FastAPI backend
  -> session authentication
  -> current signed content verification and AWS Cedar authorization
  -> FTS5 retrieval
  -> local Ollama/Gemma for ask requests with eligible evidence
  -> structured output and citation validation
  -> fresh session, permission, version and trust checks
  -> user interface
```

### Planned Stage Responsibilities

1. **React Browser Interface (`frontend/`):** Presents workspace views, package upload UI, search/query inputs, and verified citations. Performs no authoritative access control.
2. **Local FastAPI Backend (`backend/`):** Binds strictly to loopback (`127.0.0.1`), enforces request validation, authenticates sessions, and coordinates backend services.
3. **Authentication and trust.** Validate the session and verify current signed content against the live registry, hashes and time before deriving pack attributes.
4. **AWS Cedar authorization.** Require a real backend decision for each candidate pack. Only verified, current and permitted documents reach retrieval.
5. **FTS5 Retrieval (`backend/app/services/retrieval.py`):** Performs deterministic full-text search and evidence selection over verified, current, authorized chunks.
6. **Local Ollama/Gemma (`backend/app/services/local_ai.py`):** Sends retrieved evidence over loopback HTTP (`127.0.0.1:11434`) to a locally running Gemma model (`gemma4:e2b`, with `gemma3:1b` fallback). Cloud inference is prohibited.
7. **Citation validation and release.** Validate request-scoped IDs and compose the answer from exact verified excerpts. Show eligible sources alone on model failure or insufficient support, with distinct labels. Recheck session, permissions, trust, expiry and version before release. Discard stale results.

Developer A provides pure chunking and read-only retrieval. Developer B owns all database writes, including FTS5 indexing and rebuilds. When expiry or registry changes require index reconciliation, B completes a separate controlled write transaction before opening the retrieval read snapshot. Check eligibility independently of cleanup. Shared BM25 statistics leave residual ranking and timing side channels.

## 2. TrustPack Import & Verification Pipeline

1. Authenticate the session, enforce request protections and require AWS Cedar `ImportPack` on the local workspace before processing the file.
2. Bound the upload, strictly parse the JSON envelope and decode the base64 fields within the [contract limits](contracts.md#wire-format).
3. Resolve `key_id` to an enabled key in the separately installed trusted publisher registry. Never accept a verification key from an upload.
4. Verify Ed25519 over `SIGNING_DOMAIN + payload_bytes` using the exact decoded bytes without reserialization.
5. Strictly parse the signed payload and validate its schema.
6. Bind the signed key and publisher to the registry and check collection and access scope, every document SHA-256 hash, issue time and expiry.
7. Begin the SQLite import transaction with `BEGIN IMMEDIATE`. Compare the version with the collection high-water mark. Reject rollback or an equal version with a different digest. An equal version with the same digest is an idempotent duplicate.
8. For a new acceptance, atomically store the envelope, documents and chunks, advance the active pointer and high-water mark, replace active FTS rows and record the acceptance audit event. Commit once.

On failure, roll back any transaction and preserve the previous knowledge state. Keep rejected contents out of storage. A disabled key or expired version never triggers a downgrade.

## 3. Architectural Invariants

- **Offline-first & Loopback-only:** Both FastAPI and Ollama operate locally without external network calls.
- **Fail-closed:** Any verification, authentication, Cedar evaluation, or citation validation error denies access or rejects output.
- **Unprivileged AI:** The local Gemma model cannot invoke tools, alter authorization policies, or mutate verified SQLite records.

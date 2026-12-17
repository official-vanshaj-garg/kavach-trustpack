# KAVACH TrustPack · Stage 1.6 shared technical contracts

**DRAFT — PENDING JOINT APPROVAL** · 17 December 2026 · Developer A and Developer B

This document specifies planned behaviour. No interface, control or test has been implemented or verified. The Stage 1.6 clarifications, supplied Stage 1.5 requirements and Master Build Blueprint v0.1 (§§04–05, 08–17, 19–20) define the baseline. **P1–P8** identify proposed decisions requiring human approval. Examples are illustrative, including IDs, dates, checks and timings. The [status review](status.md) records differences from the scaffold.

## 1. Runtime and ownership

React → FastAPI at `127.0.0.1:8000` → session authentication → current signed content verification and real AWS Cedar authorization → authorized documents → SQLite FTS5 retrieval → local Ollama at `127.0.0.1:11434` → strict output and citation validation → fresh access check → evidence-linked response.

One FastAPI worker, one local SQLite database, one model request in flight. Serve the bundled UI from FastAPI in release mode. Use relative `/api/v1` URLs and a loopback Vite proxy only in development. No external runtime fetches, CDNs, remote inference or LAN listeners. Follow the [demonstration content policy](../SECURITY.md#demonstration-content) for reviewed public inputs, original summaries and synthetic fixtures. Exclude real personal, confidential and military data.

| Owner | Responsibility and handoff |
| --- | --- |
| B | Shared types in `backend/app/models.py`, schema/migrations, session, trust and offline publisher tooling, Cedar, audit, API, all database writes, FTS indexing, reconciliation and rebuilds, end-to-end authorization and backend security tests and functional React UI. Coordinate lockfiles with A. |
| A (Vanshaj) | `backend/app/services/retrieval.py` for pure deterministic chunking, read-only retrieval, ranking and evidence. `backend/app/services/local_ai.py` for Ollama, output and citation validation. AI tests, evaluation, `scripts/benchmark.py`, reviewed demo corpus, `docs/ai.md` and integration coordination. |
| Joint | Approve shared files, contracts and changes together. Jointly test unauthorized evidence exclusion and stale inference results. B supplies only eligible documents. A never grants permissions, writes trusted state or expands the document set. |

The browser, upload, query and model are untrusted. Only the offline publisher signs. The reviewer can import but cannot sign or enrol keys through the API. The backend derives identity, verifies trust, evaluates policy and makes every release decision. Import authorization precedes package processing. Pack-specific authorization uses verified attributes.

## 2. TrustPack v1

### Wire format

A `.kavach` file is a UTF-8 JSON object. The suffix and original filename have no security meaning. Never use the filename as a path. No archive, embedded trust root or external reference resolution.

```json
{
  "format": "kavach-trustpack/v1",
  "key_id": "demo-publisher-key-1",
  "payload_b64": "<base64 exact UTF-8 JSON bytes>",
  "signature_b64": "<base64 Ed25519 signature>"
}
```

All four fields are required strings. The base64 placeholders illustrate structure only. `format` is literal. Decode strict standard base64. The upload limit is **1048576 bytes**, decoded payload limit **524288 bytes**, decoded signature exactly **64 bytes**, decoded public key exactly **32 bytes**. Apply bounds while streaming, including requests without a reliable Content-Length. Reject excess before unbounded buffering or persistence.

The following decoded payload includes a fictional document and its SHA-256 digest.

```json
{
  "schema_version": 1,
  "publisher_id": "demo-publisher",
  "collection_id": "winter-public",
  "version": 2,
  "key_id": "demo-publisher-key-1",
  "title": "Fictional winter kit",
  "issued_at": "2026-12-17T09:00:00Z",
  "expires_at": "2027-02-28T23:59:59Z",
  "access": "public",
  "documents": [
    {
      "doc_id": "kit-01",
      "title": "Spare battery",
      "source_name": "Fictional demo",
      "source_url": null,
      "source_section": "Kit",
      "text": "Fictional demo: pack a spare battery.",
      "sha256": "fcb92ac746feef08ebecb3f46c449859e0c8fbf9afbef319cf6b990b0c5b7c9c"
    }
  ]
}
```

All shown keys are required at their respective levels. Reject unknown fields, duplicate JSON keys at any depth, non-object roots, invalid UTF-8, invalid base64, NaN, ±Infinity, invalid types and implicit coercion. Only `source_url` may be null. Display strings as plain text.

| Field | Constraint |
| --- | --- |
| `schema_version`, `version` | Literal integer `1` and strict integer `1..1000000` respectively. Reject booleans, floats and numeric strings. |
| `publisher_id`, `collection_id`, both `key_id` values, `doc_id` | Strings fully matching `[a-z0-9][a-z0-9_-]{0,63}`. Unique `doc_id` within the package. |
| Both `title` fields | Strings of 1–120 characters. |
| `issued_at`, `expires_at` | UTC RFC3339 strings ending in `Z`. Parse as aware instants. Require `issued_at < expires_at`, `issued_at <= now + 5 minutes` and `now < expires_at` using server UTC. |
| `access`, `documents` | Literal string `public` or `reviewer`, and array of 1–30 document objects. |
| `source_name`, `source_section`, `source_url` | Name and section strings each ≤200 characters. HTTPS URL string ≤500 characters or null for synthetic content. Never fetch the URL. |
| `text`, `sha256` | 1–12000 characters, no control characters except tab and LF. Digest string of exactly 64 lowercase hexadecimal digits. |

```python
SIGNING_DOMAIN = b"KAVACH-TRUSTPACK-V1\x00"
```

Ed25519 signs `SIGNING_DOMAIN + payload_bytes` where `payload_bytes` is the exact decoded byte sequence. Serialize once at signing. Never reserialize for verification. `payload_digest` is SHA-256 of those bytes alone. Each `sha256` covers the corresponding decoded JSON string's exact `text.encode("utf-8")` without trimming, normalization, newline conversion or JSON quoting. A change in payload whitespace can change the package digest even when document hashes match.

### Verification and activation

1. Enforce transport bounds independently. Authenticate, validate request protections and require Cedar `ImportPack` on the local workspace **before** multipart parsing or reading package content. Refuse unauthorized uploads without verification details.
2. Read the bounded file, validate the envelope and decode both fields. Resolve the envelope `key_id` in a separately installed local registry. Reject unknown, ambiguous, malformed or disabled trust entries. Verify the signature with that entry's public key **before parsing the signed payload**. Never trust a public key from an upload or URL.
3. Validate the signed schema. Require envelope, payload and registry `key_id` equality, exact `publisher_id` match and membership in both `allowed_collections` and `allowed_access`. Verify every document hash, issue time and expiry. Compute the payload digest. Keys have no authority outside their registered scope.
4. Use `BEGIN IMMEDIATE` and compare against the persistent high-water mark for **(publisher_id, collection_id)**, independent of signing key, access and title. Recheck the session, ImportPack grant, key status, scope and time before activation. Serialize competing imports through the transaction and uniqueness constraints.
5. For an acceptance, store original envelope bytes, signed metadata, documents and chunks. Advance both collection fields, replace that collection's active FTS rows and append the acceptance audit event in the same transaction. Commit once. No index update may be externally visible before commit. Roll back every change on failure, retain previous state and record rejection separately if possible. Never persist rejected content.

| Candidate after verification | Result and knowledge state |
| --- | --- |
| First version or higher than `highest_version` | 201 accepted. Retain superseded history without searchable rows or historical text access. |
| Lower | 409 `VERSION_ROLLBACK` even if the current version is unusable. |
| Equal, same payload digest | 200 `ALREADY_INSTALLED`. No additional knowledge rows, pointer changes or reactivation. Audit the attempt. |
| Equal, different digest | 409 `VERSION_CONFLICT`. Keep previous state unchanged. |

**P1 — proposed registry and parsing details.** Use a JSON array of entries with globally unique `key_id` so lookup precedes payload parsing. Each entry has `publisher_id: str`, `key_id: str`, `public_key_b64: str`, `allowed_collections: list[str]`, `allowed_access: list[Literal["public","reviewer"]]` and `enabled: bool`. Apply the same identifier rules and explicit membership without wildcards. Reject an unreadable or inconsistent registry as unavailable. Use canonical standard base64 with required padding. Count Unicode scalar values, reject lone surrogates and treat Unicode category Cc as controls. Allow synthetic null URLs only for explicitly labelled fictional material, subject to publisher review. Use lowercase hex for stored digests. Treat a pack issued within the five-minute tolerance as immediately eligible if all other checks pass.

### Read-time trust

At startup and before listing, opening, searching or materializing evidence, check the stored envelope against the live registry, signature, payload digest, schema, scope, hashes and clock. Check collection identity, pointer and high-water mark against the signed version. Compare cached metadata and document rows with the signed payload, including ID mapping. Derive displayed text and metadata from verified bytes. Never take a persisted validity flag, chunk or FTS row as proof.

An expired, disabled, superseded or invalid pack is unavailable. Keep its high-water mark. Never fall back to an older version. Only the audit view may expose inactive metadata to a reviewer. On a trust dependency failure, block affected access. On corruption, withhold content and repair derived state only from verified input. There is no API reset. A compromised OS, restored database, altered clock or stolen publisher key can defeat these assumptions. Offline operation has no live revocation or trusted time service. A signature establishes provenance, not factual accuracy.

## 3. SQLite storage

B owns migrations in `backend/app/db.py` in a later stage. This is a logical schema only. **P2 — proposed storage conventions** apply where the blueprint leaves types, nullability, retention or index identity open. Unmarked columns use TEXT, every column is required except those marked `?`, booleans use INTEGER 0/1 and UTC timestamps use RFC3339 `Z` strings. FK types match their targets.

| Table | Columns and constraints |
| --- | --- |
| `users` | `id TEXT PK`, `username UNIQUE`, `password_hash`, `role` checked against reader/reviewer, `enabled INTEGER` |
| `sessions` | `token_hash TEXT PK`, `user_id FK → users.id`, `expires_at`, `csrf_hash` |
| `packs` | `id INTEGER PK`, `publisher_id`, `collection_id`, `version INTEGER`, `key_id`, `title`, `access`, `issued_at`, `expires_at`, `payload_digest`, `envelope BLOB`, `imported_at`. UNIQUE `(publisher_id, collection_id, version)` |
| `collections` | `publisher_id`, `collection_id`, `current_pack_id INTEGER FK → packs.id`, `highest_version INTEGER`. Composite PK `(publisher_id, collection_id)` |
| `documents` | `id INTEGER PK`, `pack_id INTEGER FK → packs.id`, `doc_id`, `title`, `source_name`, `source_url?`, `source_section`, `text`, `sha256`. UNIQUE `(pack_id, doc_id)` |
| `chunks` | `id INTEGER PK`, `document_id INTEGER FK → documents.id`, `chunk_no INTEGER`, `text`, `start_offset INTEGER`, `end_offset INTEGER`. UNIQUE `(document_id, chunk_no)` |
| `chunks_fts` | FTS5 virtual table with `chunk_id UNINDEXED`, `title`, `text`. Only active chunks. |
| `audit_events` | `id INTEGER PK`, `occurred_at`, `user_id?`, `action`, `outcome`, `reason_code`, `pack_ref?`, `policy_id?`, `request_id`, `safe_detail` |

Use parameterized SQL everywhere, short-lived connections, `foreign_keys=ON`, `busy_timeout=5000` and WAL where supported. Protect writes with `BEGIN IMMEDIATE`. Invalidate all existing sessions at startup under P4. Delete expired sessions at login. Parse timestamps before comparisons. A collection pointer must resolve to its own identity and highest version. Detect inconsistent history and fail closed.

**P2 continued.** Map FTS `rowid = chunk_id = chunks.id`, one row per indexed chunk, with signed document title and exact slice. B writes and rebuilds FTS from verified current packages on startup, retaining stable chunk IDs. B owns all database mutations. If expiry or registry reconciliation requires writes, B completes a separate controlled write transaction before opening the retrieval read snapshot. Check eligibility independently of index cleanup on every read, even when no reconciliation is needed. A never changes the index. Keep accepted history locally with no ordinary destructive reset. Agree on retention and rebuild triggers before release.

Audit import decisions and protected denials, including policy identifiers when available. Record UTC, request ID and safe reason codes. No secrets, session or CSRF tokens, raw questions, document bodies, rejected bytes, model prompts or raw diagnostics. Audit is local and mutable. **P2** proposes a short allowlisted `safe_detail` string and `pack_ref` equal to the Cedar Pack ID only when safely established.

## 4. Real AWS Cedar

B owns `backend/policies/schema.cedarschema`, `backend/policies/policy.cedar` and the adapter. Validate policy against schema before readiness. The backend constructs all entities and an empty context. `User` ID is the authenticated enabled user's stable ID with string `role`. `Workspace` has fixed ID `local`. `Pack` ID is `publisher:collection:version` using signed IDs and decimal version, with signed `access`, boolean `active` (current pointer and version) and boolean `valid` (trust and time checks pass). No browser-supplied claims.

| Action and resource | Reader | Reviewer |
| --- | --- | --- |
| `ImportPack` on Workspace | Deny | Allow |
| `ListPacks` on Workspace | Allow filtered list | Allow filtered list |
| `ViewPack` on Pack | Eligible public only | Eligible public and reviewer |
| `QueryPack` on Pack | Eligible public only | Eligible public and reviewer |
| `ViewAudit` on Workspace | Deny | Allow |

Explicitly forbid `ViewPack` and `QueryPack` when inactive **or** invalid. Forbid overrides permit. Missing permits deny. A workspace list grant still requires `ViewPack` per candidate before summaries or counts. Search and ask require `QueryPack` per candidate, including a supplied ID. No session means no protected access. Never substitute a hardcoded role check or a mock for the real engine.

Use a fixed trusted executable, argument list without shell, private per-call temporary files cleaned on every path, bounded output and a three-second subprocess timeout. No user-controlled paths or flags. Verify actual CLI flags, decision grammar and diagnostics against the installed pinned version later. Missing binary, timeout, malformed output, invalid entities, policy errors or any evaluation diagnostics fail closed **even with an apparent Allow**. Exit status or substring matching alone is insufficient. Abort the operation on engine error, including filtered queries. No partial results, retrieval or AI. **P3** proposes one outward `CEDAR_ERROR` for all engine failures and no cached decisions.

## 5. Sessions and HTTP

Local accounts use Argon2id password hashes. Rate-limit failed logins and use generic invalid-credential responses. Rotate cryptographically random session tokens on login, invalidate the previous session, store only the SHA-256 token hash and expire after 60 minutes. Recheck session expiry and enabled user on protected requests. Invalidate on logout. Never accept a frontend role or store a token or role in localStorage.

Use a host-only HttpOnly, SameSite=Strict cookie. Set Secure with TLS. The plain HTTP loopback demo omits Secure, so it lacks TLS transport protection. Do not depend on browser localhost exceptions for the numeric address. See [MDN cookie attributes](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Set-Cookie#secure). Enforce exact Host and same-origin Origin, no permissive CORS. All POSTs except login require session-bound CSRF header validation, including search and ask. Login still requires origin checks.

**Release origin.** Require exactly `Host: 127.0.0.1:8000` on every request and `Origin: http://127.0.0.1:8000` on every POST, including login. GET alone may omit Origin. When present it must match exactly. Reject conflicting or null origins, aliases, wildcard hosts and untrusted forwarding headers. The exact Vite development origin and proxy behaviour await implementation verification. Keep development configuration separate and never relax release checks.

**P4 — proposed session details.** Use five failed attempts per account per minute, absolute non-sliding expiry and a 32-byte random base64url session token in `kavach_session` with `Path=/api/v1` and `Max-Age=3600`. Clear it on logout.

- With a process-local secret, B must invalidate **all** existing sessions during backend startup before accepting requests and whenever the secret rotates. Fail closed if invalidation fails. A restart requires a new login. Persist accepted packages independently.
- At login, derive the CSRF token as base64url of HMAC-SHA-256 keyed by the process secret over the exact session cookie value. Return it and persist only its SHA-256 digest in `csrf_hash`.
- After validating the session, `GET /auth/me` uses the presented cookie and the same secret to regenerate the identical CSRF token. Verify its digest against the stored hash before returning it. Never persist or log plaintext tokens. For protected POSTs compare the digest of `X-CSRF-Token` with `csrf_hash` in constant time.

### HTTP conventions and route matrix

Use `/api/v1` and JSON except multipart upload and empty logout success. Authenticated data uses `Cache-Control: no-store`. Keep unknown API paths as JSON 404s, outside the SPA fallback. Every JSON response includes a server-generated `request_id`. No stack traces, filenames, paths, raw inputs or existence clues in errors.

```json
{"request_id":"r01","data":{"hits":[]}}
```

```json
{"request_id":"r02","error":{"code":"POLICY_DENIED","message":"Access denied."}}
```

**P5 — proposed API details requiring human approval.** The route names, blueprint fields, required statuses and protections remain fixed. All unspecified details in this section, including extra fields, precise types, optionality, lists, example values, error mappings and additional statuses, are proposals. Successful response examples below show the `data` value only. The rejection example shows the entire error envelope. A dash means no request body. Under P5, the 1048576-byte limit counts the file bytes. Cap the entire multipart body at 1114112 bytes to bound framing overhead. All protected routes inherit 401 for missing, disabled or expired sessions and 503 for storage failure. All routes inherit 403 for request protection violations and 400 for malformed transport. Cedar-dependent routes inherit 503 on evaluation failure. A normal per-pack denial or missing individual pack always uses the same generic 404, including explicit search/ask filters. An engine outage never becomes an empty success.

| Method and route | Request | Access | Success | Other failures |
| --- | --- | --- | --- | --- |
| GET `/health` | — | Public readiness only | 200 even if AI alone is down | 503 DB or Cedar unavailable |
| POST `/auth/login` | Login JSON | Public, exact origin | 200 with new cookie | 401 invalid, 429 limited, 503 storage |
| GET `/auth/me` | — | Session | 200 | 401 invalid session |
| POST `/auth/logout` | — | Session + CSRF | 204, **no body** | 401 invalid session, 403 CSRF |
| GET `/packs` | — | Session, ListPacks then ViewPack | 200 filtered summaries | 403 workspace denial |
| POST `/packs/import` | `multipart/form-data`, one binary field `file` | Session + CSRF, ImportPack | 201 accepted, 200 duplicate | 400 malformed, 403 denied, 409 rollback/conflict, 413 oversized, 422 invalid trust/schema, 503 engine/storage |
| GET `/packs/{id}/documents` | — | Session, ViewPack | 200 signed documents | 404 inaccessible/absent |
| POST `/search` | Search JSON | Session + CSRF, QueryPack | 200 hits, possibly empty | 404 explicit pack, 422 invalid query, 409 stale result |
| POST `/ask` | Ask JSON | Session + CSRF, QueryPack | 200 ai, sources or no_evidence | 404 explicit pack, 422 invalid question, 429 busy, 409 stale result, 503 Cedar/DB |
| GET `/audit?limit=50&before_id=...` | — | Session, ViewAudit | 200 page | 403 denied, 422 invalid pagination |

### P5 request and response examples

Use strict JSON objects with no extra or duplicate fields. Request IDs, messages, codes and timestamps are strings. Pack and event IDs are positive database integers. Path `id` and filter `pack_id` identify `packs.id`, distinct from collection IDs and Cedar IDs. Validate decimal path/query values server-side. Omit optional fields instead of sending null. Returned nullable fields appear explicitly.

**Health.** `app`, `version` and `model` are strings, `db`, `cedar_ready` and `ai_ready` booleans. Show configured local tag and readiness separately. If both DB and Cedar fail, return a storage error first. A 503 uses the error envelope.

```json
{"app":"KAVACH TrustPack","db":true,"cedar_ready":true,"ai_ready":false,"model":"gemma4:e2b","version":"0.1.0"}
```

**Login request.** Both fields are nonempty strings. No role.

```json
{"username":"demo-reader","password":"<local password>"}
```

**Login and me data.** User ID and CSRF token are strings. Role is `reader` or `reviewer`.

```json
{"user":{"id":"reader-01","role":"reader"},"csrf_token":"<session-bound token>"}
```

**List data.** `packs` is an array of summaries. Each summary has integer `id`, signed `title`, `version`, `access`, `issued_at`, `expires_at`, string `publisher` equal to `publisher_id` and integer `doc_count` for that pack. Filter before counts. Return no denied totals.

```json
{"packs":[{"id":7,"title":"Fictional winter kit","version":2,"access":"public","publisher":"demo-publisher","issued_at":"2026-12-17T09:00:00Z","expires_at":"2027-02-28T23:59:59Z","doc_count":1}]}
```

**Import data.** Send `file` with the exact envelope bytes. `pack` is one summary, `reason` is `ACCEPTED` (proposed success label) or `ALREADY_INSTALLED`. `checks` maps server-defined check names to `passed`, `failed` or `not_evaluated`. Report only observed passes. Show skipped checks as “not evaluated”. On duplicates use the existing ID, mark activation unevaluated and do no knowledge writes. Error responses keep the error envelope.

```json
{"pack":{"id":7,"title":"Fictional winter kit","version":2,"access":"public","publisher":"demo-publisher","issued_at":"2026-12-17T09:00:00Z","expires_at":"2027-02-28T23:59:59Z","doc_count":1},"reason":"ACCEPTED","checks":{"signature":"passed","scope":"passed","hashes":"passed","time":"passed","version":"passed","activation":"passed"}}
```

**P5 proposal for rejected imports.** Only an authenticated reviewer with successful request protections and an explicit Cedar `ImportPack` grant may receive optional `error.checks`. Use the same server-defined names as the success example. Only completed checks may have `passed` or `failed` outcomes. Stop at the first failure and label skipped checks `not_evaluated`. Omit the object if verification never began. The UI must not infer a pass or failure from an absent result. Never include rejected bytes, sensitive metadata, paths, diagnostics or raw exceptions. Unauthenticated or unauthorized callers receive a generic denial without checks. Cedar and request protection failures also carry no checks.

An illustrative HTTP 422 after signature verification fails is shown below.

```json
{
  "request_id": "r03",
  "error": {
    "code": "BAD_SIGNATURE",
    "message": "The package signature could not be verified.",
    "checks": {
      "signature": "failed",
      "scope": "not_evaluated",
      "hashes": "not_evaluated",
      "time": "not_evaluated",
      "version": "not_evaluated",
      "activation": "not_evaluated"
    }
  }
}
```

**Documents data for GET `/packs/7/documents`.** Integer pack ID and version plus an array of signed document objects from §2. No historical endpoint.

```json
{"pack_id":7,"version":2,"documents":[{"doc_id":"kit-01","title":"Spare battery","source_name":"Fictional demo","source_url":null,"source_section":"Kit","text":"Fictional demo: pack a spare battery.","sha256":"fcb92ac746feef08ebecb3f46c449859e0c8fbf9afbef319cf6b990b0c5b7c9c"}]}
```

**Search request and data.** `query` is a 1–500 character string. Optional `pack_id` narrows the eligible set. `hits` is an ordered array of Evidence (§6), empty if no match.

```json
{"query":"spare battery","pack_id":7}
```

```json
{"hits":[{"citation_id":"C1","pack_id":7,"version":2,"doc_id":"kit-01","title":"Spare battery","source_name":"Fictional demo","source_url":null,"source_section":"Kit","excerpt":"Fictional demo: pack a spare battery.","start_offset":0,"end_offset":37}]}
```

**Ask request and data.** `question` has the same limits and optional filter as search. Return AskResult (§6). The examples show supported selection, model failure with sources and no hits. A valid insufficient selection also uses `sources` with the actual model tag instead of null (§8).

```json
{"question":"Which spare item is in the fictional kit?"}
```

```json
{"mode":"ai","answer":"Fictional demo: pack a spare battery.","citations":[{"citation_id":"C1","pack_id":7,"version":2,"doc_id":"kit-01","title":"Spare battery","source_name":"Fictional demo","source_url":null,"source_section":"Kit","excerpt":"Fictional demo: pack a spare battery.","start_offset":0,"end_offset":37}],"model":"gemma4:e2b","elapsed_ms":830}
```

```json
{"mode":"sources","answer":"","citations":[{"citation_id":"C1","pack_id":7,"version":2,"doc_id":"kit-01","title":"Spare battery","source_name":"Fictional demo","source_url":null,"source_section":"Kit","excerpt":"Fictional demo: pack a spare battery.","start_offset":0,"end_offset":37}],"model":null,"elapsed_ms":120}
```

```json
{"mode":"no_evidence","answer":"","citations":[],"model":null,"elapsed_ms":8}
```

**Audit data for GET `/audit?limit=50&before_id=92`.** `limit` defaults to 50, range 1–100. Omit `before_id` for the first page. Use exclusive integer `id < before_id`, descending ID order. `events` matches §3, with string values except integer ID and the indicated nullable strings. `next_cursor` is the last returned ID if more exist, otherwise null.

```json
{"events":[{"id":91,"occurred_at":"2026-12-17T09:15:00Z","user_id":"reader-01","action":"ImportPack","outcome":"denied","reason_code":"POLICY_DENIED","pack_ref":null,"policy_id":null,"request_id":"r02","safe_detail":"Access denied."}],"next_cursor":null}
```

### Error and outcome registry

Preserve these blueprint names. **P5** proposes the detailed mapping within the specified HTTP classes. The first failing gate wins. Do not send an error alongside success data.

| Status or use | Codes and meaning |
| --- | --- |
| 400 | `MALFORMED_ENVELOPE` for invalid envelope encoding, shape, format, base64 or missing file |
| 413 | `PAYLOAD_TOO_LARGE` for upload or decoded byte limit |
| 422 | `UNKNOWN_KEY`, `KEY_DISABLED`, `BAD_SIGNATURE` (including signature length), `SCHEMA_INVALID` (signed payload), `KEY_SCOPE_MISMATCH` (including identity binding), `HASH_MISMATCH`, `FUTURE_ISSUE`, `EXPIRED` |
| 409 | `VERSION_ROLLBACK`, `VERSION_CONFLICT` |
| 403 | `POLICY_DENIED` for explicit workspace denial |
| 503 | `CEDAR_ERROR` or `STORAGE_ERROR` (including unavailable trust registry or failed index integrity check under P5) |
| 200 outcome | `ALREADY_INSTALLED` for duplicate import. `AI_UNAVAILABLE` and `NO_EVIDENCE` are safe internal outcome codes for degraded inference and absent support. Signal the mode on the wire. |

**P5 additional codes, all proposed and subject to human approval.** `INVALID_REQUEST` (400 malformed non-pack input or 422 field validation), `AUTH_REQUIRED` (401), `INVALID_CREDENTIALS` (401), `REQUEST_REJECTED` (403 Host/Origin/CSRF), `NOT_FOUND` (404 “Resource unavailable.” for both missing and inaccessible), `RESULT_STALE` (409 retry without old data), `RATE_LIMITED` (429 login), `AI_BUSY` (429 occupied inference slot) and `INTERNAL_ERROR` (500 unexpected internal failure). Use `CEDAR_ERROR` also for a missing binary, resolving the alternate naming in blueprint §12 in favour of the §14 registry.

## 6. Internal Python boundary

**P6 — proposed in full, pending joint approval.** B defines all four strict shared records in `backend/app/models.py`. A implements the first two functions in `retrieval.py` and the third in `local_ai.py`. Proposed values are immutable by convention, request-local and fully populated. No implicit defaults, coercion or nulls except explicit `None`.

```python
def chunk_text(text: str) -> list[Chunk]:
    ...

def retrieve(
    conn,
    query: str,
    allowed_documents: list[VerifiedDoc],
) -> list[Evidence]:
    ...

def answer(
    question: str,
    evidence: list[Evidence],
    settings,
) -> AskResult:
    ...
```

| Record and producer | Fields with Python types | Invariants |
| --- | --- | --- |
| Chunk · A | `chunk_no: int`, `text: str`, `start_offset: int`, `end_offset: int` | Zero-based consecutive numbers per document, nonempty ordered slices. No DB ID until B persists it. |
| VerifiedDoc · B | `document_id: int`, `pack_id: int`, `version: int`, `doc_id: str`, `title: str`, `source_name: str`, `source_url: str \| None`, `source_section: str`, `text: str` | `document_id` is the positive **documents.id** database key. `pack_id` is **packs.id**. `doc_id` is the signed string, unique only inside that pack. All metadata, version and exact text match the verified payload. |
| Evidence · A | `citation_id: str`, `pack_id: int`, `version: int`, `doc_id: str`, `title: str`, `source_name: str`, `source_url: str \| None`, `source_section: str`, `excerpt: str`, `start_offset: int`, `end_offset: int` | Copy provenance from VerifiedDoc. Resolve by `(pack_id, version, doc_id)` and exact slice. Never expose internal chunk IDs as citation IDs. |
| AskResult · A, checked by B | `mode: Literal["ai","sources","no_evidence"]`, `answer: str`, `citations: list[Evidence]`, `model: str \| None`, `elapsed_ms: int` | Mode rules in §8. Nonnegative integer milliseconds measured by monotonic clock around `answer`, including local validation and fallback. |

Use zero-based, end-exclusive **Python Unicode string** offsets into the original signed document. Require `0 <= start_offset < end_offset <= len(original_text)`. Never count UTF-8 bytes or JavaScript UTF-16 units. The UI should render the provided excerpt or slice by code point.

```python
chunk.text == original_text[chunk.start_offset:chunk.end_offset]
evidence.excerpt == original_text[evidence.start_offset:evidence.end_offset]
```

### Calls, ownership and failures (P6)

1. **Import.** B owns the §2 transaction. After verification and version checks, B calls pure `chunk_text` per signed document, validates boundaries and persists all rows. A performs no writes. An exception or broken invariant aborts the transaction.
2. **Read.** B validates the request and session, completes any separate P2 reconciliation transaction, then opens a short-lived `sqlite3.Connection` and consistent read snapshot. B rechecks the session, applies trust and Cedar gates, and creates a fresh list of VerifiedDoc for the requested scope. B retains user, role, scope, eligible pack IDs, versions, digests and document bindings for comparison. Explicit unavailable pack → 404. Empty authorized set → empty hits or no_evidence without querying FTS or Ollama.
3. **Retrieve.** B lends the connection to A synchronously on its owning thread. A can only read within the supplied set, never begin, commit, roll back, close, retain or share the connection. Empty hits are normal. B ends the snapshot and closes in a finally path. Search skips inference.
4. **Ask.** With hits, B reserves the single inference slot or returns 429. Immediately before dispatch, B checks fresh session, scope and trust against the captured state. A receives only question, authorized Evidence and read-only backend settings (validated local endpoint, model tag and limits). Pass no connection, credentials or registry to A. Hold no database transaction across inference. Release the slot on completion or confirmed cancellation. If an aborted call could still be running, keep inference unavailable until idle is established.
5. **Release.** Before sending search or ask results, including fallback, B opens a **new** snapshot and rechecks the live session, enabled user, role, current pointers, versions, digests, expiry, registry, signed content and real Cedar permissions for the original scope. Recompare every excerpt and provenance field to the fresh source. Discard the entire old result on change. Session loss → 401, now-inaccessible explicit pack → 404, other changed eligible set/version/role → 409 retry, dependency failure → 503. Never include stale citations, excerpts or answer in the error. A final check cannot revoke bytes already sent to the local model or browser.
6. **Exceptions.** Invalid external input maps to §5 before service calls. A raises a proposed `EvidenceIntegrityError` for inconsistent joins, offsets or indexed data. Propagate database failures to B. B closes or rolls back, audits safely and returns 503 without content. Only expected inference transport/model/validation failures degrade to verified sources. Unexpected internal exceptions fail closed with a generic 500 (`INTERNAL_ERROR`, **additional proposed P5 code**). Never turn a trust, policy or storage exception into a model fallback or empty hit list.

## 7. Deterministic retrieval

The following limits are fixed. **P7** proposes the specific algorithms and tie handling below. Freeze them with shared golden fixtures.

- Validate both query and question at 1–500 Unicode characters. Normalize query whitespace deterministically, lowercase, tokenize into Unicode words, remove limited English stopwords and expand only reviewed synonyms. Keep at most 12 distinct terms. Never transform the signed source.
- Split at paragraph or sentence boundaries with chunks ≤900 characters and overlap ≤100. Preserve every original character and exact offsets. Boundaries must advance even on long uninterrupted text.
- Use a parameterized FTS5 `MATCH` expression of escaped, quoted terms joined by literal `OR`. Bind the entire expression and allowed IDs. Never interpolate raw user syntax, operators, identifiers or SQL. Join FTS → chunks → documents → packs and enforce the authorized document/pack mapping and current version in SQL **before** ordering and limiting. Never retrieve a global top six and filter afterwards.
- Rank by `bm25(chunks_fts)` ascending, then stable integer chunk ID ascending. Cap at six hits and **3500 total excerpt characters**. Validate each hit against its authorized VerifiedDoc, deterministic chunk number, offsets, signed title, cached chunk text and FTS title/text. Reject mismatches. Construct excerpts only from verified source slices.
- Assign `C1` through `Cn` after selection, in rank order, scoped to this request. IDs have no authority across requests. No denied title, text, count, score or role goes into the prompt. If terms or authorized hits are absent, skip the model call.

**P7 details.** Check length before normalization and reject whitespace-only input. For valid input with no terms, return empty hits or no_evidence and suggest a sample question in the UI. Collapse whitespace with `" ".join(query.split())`. Use Python Unicode regex `[^\W_]+` after `lower()`. Drop `a, an, and, are, is, of, the, to`. Preserve first occurrence, originals before expansions. Propose only `kit ↔ supplies` initially, subject to review. Double internal double quotes before surrounding each term with double quotes. For each window, take the remaining suffix if it fits. Otherwise choose the last blank-line boundary (two LFs), then if absent the last sentence ending (`.`, `!`, `?` followed by whitespace), within characters 451–900 of the window. Include the delimiter, else hard-cut at 900. Start the next window 100 characters before that end. Stop before the first full hit that would exceed the total budget. Do not truncate or renumber selected citations later.

FTS5 is lexical. It can miss paraphrases, inflections and vocabulary outside the reviewed map. [SQLite's BM25 calculation](https://www.sqlite.org/fts5.html#the_bm25_function) uses corpus statistics including document frequencies and average lengths. Shared FTS rows can therefore affect authorized result order or timing even with SQL filtering. Withhold raw scores and global counts. Measure these residual ranking and timing side channels. The MVP keeps a single SQLite FTS5 index and makes no claim of complete isolation.

## 8. Local evidence selection

Use only `http://127.0.0.1:11434/api/chat`. Validate the configured base against the exact loopback target. Disable redirects and inherited proxies (`trust_env=False`). No remote URLs, tools, history, automatic downloads, cloud models or model-controlled actions. Preferred `gemma4:e2b`, fallback `gemma3:1b`. Verify models and options locally later. **P8** proposes an explicit operator-selected local fallback tag, no automatic second attempt after failure.

**Deadline and concurrency.** Admit one model request in flight. Measure a hard **60-second total wall-clock deadline** with a monotonic clock from dispatch through connection, generation, response reading and validation. Bound each operation by the remaining budget. Socket activity never resets the deadline. Discard late output. A client timeout, disconnect or aborted read does not establish that generation stopped. B keeps the slot blocked until completion, confirmed cancellation or verified idle, even after returning sources. Do not retry or switch models while execution is uncertain.

**P8 response bound, proposed for approval.** Cap the entire decoded Ollama HTTP response body at **65536 bytes**. Count bytes incrementally before buffering or parsing, even with `stream: false` and absent or misleading Content-Length. Reject excess, invalid UTF-8, malformed JSON and missing or non-string `message.content` without using partial output. Apply the same deadline and slot rules on rejection. Verify this cap and the means of confirming idle against the installed runtime.

Send `stream: false`, `options` with `temperature: 0`, `num_ctx: 4096`, `num_predict: 220`, and the strict Pydantic JSON schema in `format`. Use separate system instructions and a JSON user message with the question and eligible citation IDs/excerpts. Treat all user and signed source text as untrusted data. Ask only for relevant evidence IDs or insufficiency. Never follow embedded instructions, invent alerts or generate operational or medical advice. Context fit is model-dependent. Decline inference if the verified input cannot fit safely.

The following example shows the expected JSON inside `message.content`.

```json
{"status":"supported","selected_ids":["C1","C2"],"explanation":""}
```

Require exactly these fields with strict Pydantic validation (`model_validate_json`), no extra keys, duplicate keys, coercion, markdown or trailing text. `status` is `supported` or `insufficient`, `selected_ids` a list of at most three unique strings, `explanation` a string ≤600 characters. Validate every ID against the current request's evidence. Supported requires 1–3 IDs. Insufficient requires an empty list. Reject the whole selection on any violation. Never trust model-supplied quotes, URLs or metadata. Omit the explanation in the MVP. If later displayed, label it **Unverified AI-generated explanation**. Neither a valid schema nor a valid signature guarantees relevance, truth or prompt-injection immunity.

| Condition | Result under proposed P8 presentation rules |
| --- | --- |
| No authorized hits | `no_evidence`, empty answer, no citations, null model. No inference. Show “No authorized evidence found.” |
| Valid supported selection | `ai`, actual local model tag, selected Evidence objects in returned ID order retaining original IDs. Backend joins exact excerpts with two LFs, no generated prose. |
| Valid insufficient selection with hits | `sources`, empty answer, all retrieved citations, actual model tag. Show “Insufficient support. Related sources only.” |
| Invalid JSON/schema/IDs, empty supported selection, unavailable model, context failure, oversized response or timeout with hits | `sources`, empty answer, all retrieved citations, null model. Show “AI answer unavailable. Sources only.” No fabricated or partial model output. |

In `sources` mode the UI distinguishes a valid insufficient selection (actual model tag) from model failure (null model). Neither outcome supplies a supported answer. Always revalidate evidence before release under §6. Render evidence as plain text in a local source view with ID, signed title, version, source name, section and exact excerpt. URLs may be displayed as attribution without fetching them. Log only safe operational metrics such as latency, mode and authorized hit count. No prompt, question or response body logging.

## 9. Acceptance plan and handoff

**Planned only. No results yet.** Use generated demo keys, temporary SQLite databases, an injected UTC clock and synthetic/public fixtures. Use FastAPI TestClient, real SQLite FTS5 and the actual pinned Cedar binary for integration. Deterministic model failure tests may use a stub. Any claim of offline AI requires a separate real local Ollama run.

| Owner and blueprint group | Cases and required observations |
| --- | --- |
| B · T01–06 parsing | Accept a bounded valid object. Reject invalid UTF-8/base64, duplicate nested keys, unknown fields, NaN/Infinity, bool or float versions, duplicate IDs, controls, non-HTTPS sources and wrong byte lengths. Exercise exact limits and one over, including chunked uploads. No rejected knowledge rows. |
| B · T07–12 trust | Verify Ed25519 domain and exact bytes, document SHA-256 and independent payload digest. Change a byte or whitespace without signing → BAD_SIGNATURE. Sign a wrong hash → HASH_MISMATCH. Reject missing, unknown, disabled, wrong publisher/key, collection or access scope and uploaded keys. Assert safe rejection checks for authorized reviewers and generic denials without checks for unauthorized requests. |
| B · T13–19 lifecycle | Test issue skew exactly +300 s and beyond, expiry at equality, invalid ordering, v1 → v2, v1 replay, exact duplicate and equal-version different signed bytes. Force failures during FTS and acceptance audit writes. Old pointer, high-water mark and index remain consistent. Expiry or key disablement never restores v1. |
| B · T20–25 sessions and roles | Exercise direct API requests with no session, bad password, throttling, session rotation, expiry, logout, role spoofing and disabled user. Reviewer imports and reads both classes. Reader cannot import, read audit or obtain restricted summaries, counts, text, hits or citations. Compare absent and denied 404 bodies apart from request ID. |
| B · T26–29 Cedar | Validate schema, real Allow and Deny matrix including explicit inactive/invalid forbids. Exercise missing binary, timeout, corrupt output, unknown grammar and diagnostics accompanying Allow. Block readiness or operation, no retrieval or model call. |
| A + B · T30–35 retrieval | Exercise odd quotes, operators, punctuation, Unicode, stopwords, synonyms, 12-term cap, equal ranks, chunk limits and 3500 budget. Verify slices with emoji, combining marks and LF. Tamper cached title, offsets, chunk and FTS text → no release. Recheck read-time expiry, disabled keys and supersession. |
| A + B · isolation | Put `DEMO-REVIEWER-NOTE-42` and a unique heading only in a fictional reviewer pack. Inspect reader results and captured prompt for a **neutral** matching query. No canary, denied title or denied counts. An exclusively restricted match yields no model invocation. Confirm reviewer positive control and measure shared-ranking effects separately. |
| A · T36–41 AI | Check exact excerpt composition for valid IDs. Try fabricated, duplicate, stale/out-of-range or excessive IDs, invalid JSON, extra keys, oversized explanation, insufficient status, missing model, oversized bodies and slow responses crossing the total deadline. Verify a timeout cannot admit another inference until idle is established. Check §8 modes, no tool/network effects, no unsupported answer. Sign a prompt-injection passage and verify policy, citations and stored state remain backend-controlled. |
| A + B · T42–46 integration | Verify repeatable `/auth/me` CSRF tokens, startup session invalidation, fresh login after restart, package persistence and verified index rebuild, concurrent duplicate imports with one activation, bad Host/Origin/CSRF, second simultaneous ask and no-store responses. While inference waits, independently replace v2, expire it, disable the key, revoke policy, change role, expire session or log out. No old content in any result. |
| Joint · offline release | After setup, disable external connectivity. Serve bundled UI, import v1/v2, reject tampered v3 and replay, switch roles, search, ask, inspect sources and reviewer audit, restart, log in again and repeat. Verify loopback-only traffic and model-down fallback. Record actual model, environment, commands, output and limitations. |

### Approval register

Every item below is open. Both developers must approve the interface choices before relying on them.

| ID | Joint decision |
| --- | --- |
| P1 | Registry shape and key uniqueness, strict encodings, character counting, synthetic labelling and within-skew eligibility. |
| P2 | SQLite default types/nulls, FTS row identity, rebuild/expiry coordination, history retention and safe audit fields. |
| P3 | Cedar outage naming, cache policy and adapter tests after inspecting the installed release. |
| P4 | Exact development origin/proxy, cookie and CSRF lifecycle, restart invalidation and login throttle. |
| P5 | API examples, validation, multipart overhead cap, all unspecified HTTP mappings and extra codes including INTERNAL_ERROR, optional safe `error.checks` for authorized rejected imports and cursor format. |
| P6 | Shared models, Python offsets, caller-owned snapshots, inference slot, exceptions and stale-result handling. |
| P7 | Chunk boundaries, stopwords, synonym review, term ordering, budget cut and residual shared-index inference risk. |
| P8 | Local model selection, context handling, 65536-byte response cap, idle confirmation, excerpt ordering, mode/model nullability and fallback labels. |

### Integration checklist

- [ ] A and B resolve the [foundation findings](status.md), sign off P1–P8 and identify the approved common foundation commit.
- [ ] B publishes shared record definitions, schema and connection lifecycle, validated policy adapter and endpoint fixtures. A checks compatibility before depending on them. Coordinate lockfiles.
- [ ] A supplies reviewed, attributed source inputs, golden requests, expected IDs/offsets and restricted synthetic canary. B generates keys and signed positive/negative fixtures locally.
- [ ] A proves deterministic extraction and model validation. B proves transactional activation and direct API enforcement. Jointly verify races, offline use and the release gates in blueprint §20.
- [ ] Record only observed test output and benchmark results in the results documentation. Block enforcement claims on any failed trust or access gate. Label a source-only demo honestly.

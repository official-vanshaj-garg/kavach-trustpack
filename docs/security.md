# Security Architecture & Engineering Controls

> [!NOTE]
> **Status:** Planned design specification (Stage 1: Repository Foundation). No runtime security controls are implemented yet. This prototype carries no security accreditation and is not production-ready.

## 1. Threat Model & Scope Boundaries

- **Operational Context:** Independent, defence-inspired offline-first workspace prototype for AWS Winter Hacks 2026. Not an official military system.
- **Data Classification:** Strictly public information and explicitly labelled fictional demonstration data. Never store or process real military, classified, or confidential data.
- **Execution Boundary:** Single-workstation local deployment where FastAPI and Ollama bind exclusively to loopback (`127.0.0.1`).

## 2. Mandatory Security Invariants

Per [`AGENTS.md`](../AGENTS.md), all subsequent development must uphold:

1. **Mandatory Real AWS Cedar Authorization:** Backend endpoints must evaluate authorization through the real AWS Cedar CLI (`cedar`), never mocked or skipped.
2. **Fail-Closed Behavior:** Any failure in cryptographic verification, trust registry lookup, session authentication, Cedar policy evaluation, or citation validation must deny the operation.
3. **No Frontend-Only Authorization:** Frontend UI state may reflect permissions for usability, but security enforcement lives strictly in the backend.
4. **Verified, Current, Authorized Knowledge Only:** Unverified, untrusted, expired, rolled-back, or unauthorized packages/documents must never enter FTS5 search results or model prompts.
5. **Local Inference Only (No Cloud Fallback):** Queries must run solely against local Ollama/Gemma; if Ollama is unavailable or times out, return an explicit failure rather than calling external APIs.
6. **Unprivileged AI Execution:** The Gemma model receives grounded context only and has zero capability to execute tools, call APIs, modify permissions, or write to trusted storage.
7. **Secret Hygiene:** Private keys, `.env`, runtime databases (`data/`), credentials, and model weights must never be committed to Git.

## 3. Planned Verification Controls

- **Cryptographic Integrity & Authenticity:** Ed25519 signature verification over TrustPack manifests and SHA-256 verification of every included document.
- **Trust & Freshness:** Publisher verification against the local trusted publishers registry, expiration enforcement, and monotonic version enforcement to block rollback attacks.
- **Password & Session Security:** Planned `argon2-cffi` password hashing and bounded session lifetimes (`KAVACH_SESSION_MINUTES`).
- **Upload Limits:** Planned request/upload size bounds (`KAVACH_MAX_UPLOAD_BYTES`) to prevent unbounded memory/disk consumption.
- **Audit Logging:** Planned local audit trail for authentication, authorization decisions, and TrustPack import outcomes.

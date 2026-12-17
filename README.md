# KAVACH TrustPack

> **When connectivity disappears, trust shouldn't.**

**KAVACH TrustPack** is an independent, defence-inspired, offline-first knowledge workspace built for **AWS Winter Hacks 2026**.

> [!NOTE]
> **Disclaimer:** This is an independent hackathon prototype and is **not** an official military application. Only public information and explicitly labelled fictional demonstration data will be used.

## Current Development Status

**Stage 1: Repository Foundation (Complete — Pending Human Review)**

- All application features, database schemas, API endpoints, cryptographic pipelines, Cedar policies, AI services, and UI components described in this repository are **planned, not yet implemented**.
- No dependencies have been installed yet, and no tests or benchmarks have been run.
- **Feature freeze:** 19 December 2026, 6 PM IST
- **Submission deadline:** 20 December 2026, 6 PM IST

## Project Purpose & Offline-First Design

In disconnected or intermittent environments, teams still need high-assurance operational and winter-preparedness guidance without relying on cloud connectivity or unverified files. KAVACH TrustPack is designed as a single-workstation, loopback-only workspace where:

1. **Knowledge is packaged and cryptographically signed** offline as TrustPacks.
2. **Every imported package is verified locally** before storage (Ed25519 signature, SHA-256 document hashes, trusted publisher registry, expiry, and monotonic version checks).
3. **Every query and document access is authorized** by a real AWS Cedar policy engine on the local backend (fail-closed).
4. **Assistance runs completely offline** via local Ollama/Gemma inference over verified, authorized SQLite FTS5 chunks, with deterministic citation validation.

## Planned Architecture Overview

*All stages below are planned and not yet implemented:*

- **Query & Assistance Flow:**
  `React browser interface` → `local FastAPI backend` → `authentication and AWS Cedar authorization` → `verified current SQLite knowledge` → `FTS5 retrieval` → `local Ollama/Gemma` → `citation validation` → `user interface`
- **TrustPack Import Pipeline:**
  Separately validates `Ed25519 signatures`, `SHA-256 document hashes`, `publisher trust`, `package expiry`, and `monotonic versions` before transactional storage in SQLite.

See [`docs/architecture.md`](./docs/architecture.md) for the full planned flow.

## Planned Technology Stack

*Planned stack only — dependencies are not yet installed in this stage:*

- **Backend:** Python 3.12, FastAPI, Uvicorn, Pydantic v2, `pydantic-settings`, SQLite with FTS5
- **Security & Crypto:** `cryptography` (Ed25519, SHA-256), `argon2-cffi`, `python-multipart`, AWS Cedar CLI (`cedar`)
- **Local AI:** `httpx`, Ollama, Gemma 4 E2B (with Gemma 3 1B fallback)
- **Frontend:** React, TypeScript, Vite, Plain CSS, `lucide-react` (Node.js 22 LTS preferred, subject to compatibility verification)
- **Testing:** `pytest`, `pytest-cov`

## Repository Structure

```text
backend/
  app/services/       # Planned backend service modules
  policies/           # Planned AWS Cedar policy & schema files
  tests/              # Planned unit, integration, and fixture tests
frontend/
  src/                # Planned React + TypeScript UI (api, types, components, pages, styles)
scripts/              # Planned helper and evaluation scripts
demo/                 # Planned public & fictional demo corpora, signed packs, expected outputs
docs/                 # Engineering documentation
```

## Team Responsibilities

- **Developer A — Vanshaj:** Repository foundation and integration, deterministic chunking, SQLite FTS5 retrieval (`retrieval.py`), evidence selection, citation validation, Ollama/Gemma integration (`local_ai.py`), AI tests/security/evaluation, `scripts/benchmark.py`, demo corpus preparation, and `docs/ai.md`.
- **Developer B:** Shared backend infrastructure, FastAPI API wiring, authentication and session management, database models/migrations, TrustPack generation and verification (Ed25519, SHA-256), AWS Cedar integration, audit logging, security/backend integration tests, functional React frontend, and shared dependency lockfiles (coordinated with Developer A).
- **Developer C:** Optional support for isolated UI components, documentation, and manual testing.

See [`AGENTS.md`](./AGENTS.md) for branch workflow and mandatory security rules.

## Documentation Index

- [`docs/architecture.md`](./docs/architecture.md) — Planned system and import architecture
- [`docs/contracts.md`](./docs/contracts.md) — Pending formal API, DB, and TrustPack contracts
- [`docs/security.md`](./docs/security.md) — Planned security architecture and threat boundaries
- [`docs/environment.md`](./docs/environment.md) — Planned runtime environment and variables (installation pending)
- [`docs/setup.md`](./docs/setup.md) — Pending setup guide (dependencies not yet installed)
- [`docs/ai.md`](./docs/ai.md) — Planned local AI, FTS5 retrieval, and citation validation design
- [`docs/results.md`](./docs/results.md) — Evaluation and test results (not yet tested)
- [`docs/status.md`](./docs/status.md) — Project milestones and Stage 1 status
- [`SECURITY.md`](./SECURITY.md) — Prototype security scope, limitations, and vulnerability reporting
- [`THIRD_PARTY_NOTICES.md`](./THIRD_PARTY_NOTICES.md) — Planned vs. verified dependency and license tracking

## Licensing

Original project code is proposed to be licensed under the MIT License (Copyright 2026 KAVACH TrustPack contributors), subject to human team review before committing — see [`LICENSE`](./LICENSE).

Third-party dependencies, public source material, and Gemma model weights are **not** covered by this project's MIT License; see [`THIRD_PARTY_NOTICES.md`](./THIRD_PARTY_NOTICES.md).

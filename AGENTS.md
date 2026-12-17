# AGENTS.md — Coding-Agent & Contributor Rules

This file defines mandatory ownership boundaries, Git workflow rules, and security invariants for all human contributors and coding agents working in **KAVACH TrustPack**.

## 1. Team Ownership Boundaries

### Developer A — Vanshaj

Owns:
- Repository foundation and integration
- `backend/app/services/retrieval.py`
- `backend/app/services/local_ai.py`
- AI-specific tests
- Pure deterministic chunking
- Read-only SQLite FTS5 retrieval
- Evidence selection
- Citation validation
- Ollama and Gemma integration
- AI security and evaluation
- `scripts/benchmark.py`
- Demo corpus preparation
- `docs/ai.md`

### Developer B

Owns:
- Shared backend infrastructure
- FastAPI wiring, including all protected API routes
- Authentication and session management
- Shared Python models in `backend/app/models.py` and database migrations
- All database mutations, including FTS indexing, reconciliation and rebuilds
- TrustPack generation and verification
- Ed25519 and SHA-256
- AWS Cedar integration
- Audit logging
- Security and backend integration tests, including end-to-end authorization tests
- Functional React frontend
- Shared dependency lockfiles, following coordination with Developer A

### Joint responsibilities

- Developers A and B jointly test unauthorized evidence exclusion and stale inference results.
- Shared files and contracts require agreement from both developers before changes. Ownership assigns implementation responsibility and does not permit unilateral changes to shared interfaces.

### Developer C

- Optional support for isolated UI components, documentation, and manual testing.

## 2. Git Workflow

- `main`: stable, reviewed foundation and integrated features
- `feat/local-ai`: Developer A
- `feat/backend-security`: Developer B
- `feat/frontend`: Developer B's subsequent frontend milestone
- `feat/ui-polish`: optional Developer C
- `fix/*`: release-blocking fixes

Rules:
- Feature branches must originate from the approved common foundation commit.
- **No** direct feature pushes to `main`.
- **No** force pushes (`git push --force`) or destructive resets (`git reset --hard`) on shared branches.

## 3. Mandatory Security Rules

1. **Real AWS Cedar backend authorization is mandatory.**
2. **Trust and authorization failures must fail closed.**
3. **No frontend-only authorization.**
4. **Only verified, current, and authorized content may reach retrieval or AI.**
5. **Local inference only.**
6. **No silent cloud AI fallback.**
7. **FastAPI and Ollama must bind to loopback.**
8. **The AI model cannot execute tools, grant permissions, or modify trusted information.**
9. **Never commit private keys, credentials, databases, or model binaries.**
10. **Never fabricate test results or implementation progress.**
11. **No real military, confidential or personal information.** Follow the [demo content policy](SECURITY.md#demonstration-content) for source inputs and generated artifacts.

## 4. Coding-Agent Operational Discipline

- Inspect existing files and `git status` before making edits.
- Respect ownership boundaries; coordinate cross-boundary changes before touching files owned by another developer.
- Avoid unrelated changes or opportunistic rewrites outside your assigned scope.
- Never claim a feature is implemented or a test passes without actually running and observing the output.
- Report actual tests run and exact command outputs.
- Keep documentation honest: clearly separate planned design from verified implementation.

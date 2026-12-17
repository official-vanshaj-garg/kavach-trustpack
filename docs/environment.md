# Environment & Dependency Specification

> [!IMPORTANT]
> **Status:** Environment and dependency installation is **pending**. No runtimes, packages, or models have been installed in this workspace during Stage 1, and no lockfiles (`requirements.lock`, `package-lock.json`) exist yet.

## 1. Planned Runtime & Tooling Stack

| Component | Target Version / Spec | Status |
| --- | --- | --- |
| Python | 3.12 | Pending installation & verification |
| Backend Frameworks | FastAPI, Uvicorn, Pydantic v2, `pydantic-settings` | Pending installation & verification |
| Storage & Search | SQLite with FTS5 | Pending verification |
| Cryptography & Auth | `cryptography` (Ed25519, SHA-256), `argon2-cffi`, `python-multipart` | Pending installation & verification |
| HTTP Client | `httpx` | Pending installation & verification |
| Policy Engine | AWS Cedar CLI (`cedar`) | Pending installation & verification |
| Local AI Runtime | Ollama | Pending installation & verification |
| Local Models | Gemma 4 E2B (primary), Gemma 3 1B (fallback) | Pending download & verification |
| Node.js | 22 LTS preferred (subject to compatibility verification) | Pending installation & verification |
| Frontend Stack | React, TypeScript, Vite, Plain CSS, `lucide-react` | Pending installation & verification |
| Testing | `pytest`, `pytest-cov` | Pending installation & verification |

## 2. Environment Variables (`.env.example`)

Local configuration uses non-secret blueprint defaults defined in [`.env.example`](../.env.example):

| Variable | Blueprint Default | Purpose |
| --- | --- | --- |
| `KAVACH_DB` | `./data/kavach.sqlite3` | Local SQLite database path |
| `KAVACH_TRUST_REGISTRY` | `./data/trusted_publishers.json` | Trusted publisher public-key registry path |
| `KAVACH_CEDAR_BIN` | `cedar` | AWS Cedar CLI executable name or path |
| `KAVACH_POLICY` | `./backend/policies/policy.cedar` | Cedar policy file path |
| `KAVACH_SCHEMA` | `./backend/policies/schema.cedarschema` | Cedar schema file path |
| `KAVACH_MODEL` | `gemma4:e2b` | Default local Ollama model identifier |
| `KAVACH_OLLAMA_URL` | `http://127.0.0.1:11434` | Loopback Ollama API endpoint |
| `KAVACH_AI_TIMEOUT` | `60` | Local AI request timeout (seconds) |
| `KAVACH_MAX_UPLOAD_BYTES` | `1048576` | Maximum TrustPack upload size (1 MiB) |
| `KAVACH_SESSION_MINUTES` | `60` | Session expiration duration (minutes) |

## 3. Lockfile Policy

- `requirements.lock` and `package-lock.json` will **not** be generated until actual dependencies are installed and verified on the target development environment.
- Lockfiles are intentionally **not** ignored by [`.gitignore`](../.gitignore) so reproducible dependency graphs can be committed once created (coordinated by Developer B with Developer A).

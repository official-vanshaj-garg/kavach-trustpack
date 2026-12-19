# Environment & Dependency Specification

> [!IMPORTANT]
> **Status:** Backend Python dependencies, SQLite FTS5 and the Cedar CLI are installed and smoke-tested on Developer B's machine (§2a); `requirements.lock` exists. Ollama, local models, Node 22 and `package-lock.json` are still **pending**.

## 1. Planned Runtime & Tooling Stack

| Component | Target Version / Spec | Status |
| --- | --- | --- |
| Python | 3.12 | Pending installation & verification |
| Backend Frameworks | FastAPI, Uvicorn, Pydantic v2, `pydantic-settings` | Pending installation & verification |
| Storage & Search | SQLite with FTS5 | Pending verification |
| Cryptography & Auth | `cryptography` (Ed25519, SHA-256), `argon2-cffi`, `python-multipart` | Pending installation & verification |
| HTTP Client | `httpx` | Pending installation & verification |
| Policy Engine | AWS Cedar CLI `cedar-policy-cli 4.16.0` | Verified on macOS arm64 (Developer B) and Windows x64 (Developer A, PR #2 review); install with `scripts/install_cedar.py` ([setup](setup.md#aws-cedar-cli-setup)) |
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
| `KAVACH_CEDAR_BIN` | `cedar` | AWS Cedar CLI executable name (on `PATH`) or path; locally `./tools/cedar/cedar` or `./tools/cedar/cedar.exe` |
| `KAVACH_POLICY` | `./backend/policies/policy.cedar` | Cedar policy file path |
| `KAVACH_SCHEMA` | `./backend/policies/schema.cedarschema` | Cedar schema file path |
| `KAVACH_MODEL` | `gemma4:e2b` | Default local Ollama model identifier |
| `KAVACH_OLLAMA_URL` | `http://127.0.0.1:11434` | Loopback Ollama API endpoint |
| `KAVACH_AI_TIMEOUT` | `60` | Local AI request timeout (seconds) |
| `KAVACH_MAX_UPLOAD_BYTES` | `1048576` | Maximum TrustPack upload size (1 MiB) |
| `KAVACH_SESSION_MINUTES` | `60` | Session expiration duration (minutes) |

## 2a. Verified on Developer B's machine (18 December 2026)

Observed command output only. Developer A's environment, Ollama, models and Node 22 are not covered.

| Item | Observed |
| --- | --- |
| OS / CPU | macOS 26.7.3, arm64 |
| Python | 3.12.16 (Homebrew `python@3.12`), project `.venv/` |
| SQLite (Python `sqlite3`) | 3.54.1; in-memory FTS5 table with `MATCH` and `bm25()` succeeded |
| Cedar CLI | `cedar-policy-cli 4.16.0`, official release asset `cedar-policy-cli-aarch64-apple-darwin.tar.xz`, SHA-256 checked against the published `.sha256`, placed in ignored `tools/cedar/cedar` |
| Ed25519 | `cryptography` 51.0.1: sign/verify over `SIGNING_DOMAIN + payload` passed; modified payload raised `InvalidSignature` |
| Python packages | Exact versions in [`requirements.lock`](../requirements.lock) (`pip freeze`) |

Cedar 4.16.0 observations relevant to the adapter (P3): `cedar validate -s <schema> -p <policy>` passed for a draft schema and the blueprint §11 policy. `--request-json` requires entity UID **strings** such as `"principal": "User::\"reader-01\""`; the `{"type","id"}` object form from blueprint §12 is rejected with exit 1. `cedar authorize ... -v` printed `ALLOW` with exit 0 and `DENY` with exit 2. A request for a principal missing from the entities file printed `DENY` with exit 2 **and** an `error while evaluating policy` line, so the adapter must treat any diagnostic as fail-closed rather than relying on the exit code.

## 3. Lockfile Policy

- `requirements.lock` is generated with `pip freeze` from the verified project `.venv/`. `package-lock.json` will be generated once the frontend is initialised with Node 22.
- Lockfiles are intentionally **not** ignored by [`.gitignore`](../.gitignore) so reproducible dependency graphs can be committed once created (coordinated by Developer B with Developer A).

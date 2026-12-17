# Third-Party Notices

This document tracks third-party software dependencies, tools, model weights, and public reference materials used or planned for **KAVACH TrustPack**.

> [!IMPORTANT]
> The proposed MIT License in [`LICENSE`](./LICENSE) applies **only** to original code authored by KAVACH TrustPack contributors (subject to human team review before committing). It does **not** cover third-party dependencies, public source material, or Gemma model weights, each of which remains governed by its own respective license and terms of use.

## 1. Verified Installed Dependencies

**None at this stage (Stage 1: Repository Foundation).**

No Python packages, Node.js packages, AWS Cedar CLI binaries, Ollama runtimes, or model weights have been installed or license-verified in this workspace yet. Dependency lockfiles (`requirements.lock`, `package-lock.json`) and verified license details will be recorded only after actual installation and inspection.

## 2. Planned Dependencies (Not Yet Installed or Verified)

The following components are part of the planned technology stack. Upstream licenses listed here have **not** been independently verified against installed package metadata in this repository:

| Component | Category | Status | Notes |
| --- | --- | --- | --- |
| Python 3.12 | Runtime | Planned — not yet verified | Backend language runtime |
| FastAPI | Python library | Planned — not yet verified | Local HTTP API framework |
| Uvicorn | Python library | Planned — not yet verified | ASGI server |
| Pydantic v2 & `pydantic-settings` | Python libraries | Planned — not yet verified | Validation and configuration |
| SQLite (with FTS5) | Embedded database | Planned — not yet verified | Local storage and full-text search |
| `cryptography` | Python library | Planned — not yet verified | Ed25519 signatures and SHA-256 hashing |
| `argon2-cffi` | Python library | Planned — not yet verified | Password hashing |
| `python-multipart` | Python library | Planned — not yet verified | Multipart package upload handling |
| `httpx` | Python library | Planned — not yet verified | Loopback HTTP client for Ollama |
| `pytest` & `pytest-cov` | Python libraries | Planned — not yet verified | Unit/integration tests and coverage |
| AWS Cedar CLI (`cedar`) | External CLI tool | Planned — not yet verified | Policy evaluation and authorization |
| Ollama | Local inference runtime | Planned — not yet verified | Local model execution |
| Gemma 4 E2B (with Gemma 3 1B fallback) | Model weights | Planned — not yet verified | Governed by Gemma Terms of Use / upstream model license, not MIT |
| Node.js 22 LTS | Runtime | Planned — not yet verified | Frontend build tooling (subject to compatibility verification) |
| React | Frontend library | Planned — not yet verified | Browser UI |
| TypeScript | Frontend language | Planned — not yet verified | Typed frontend source |
| Vite | Frontend bundler | Planned — not yet verified | Local dev server and static bundle |
| `lucide-react` | Frontend library | Planned — not yet verified | UI icons |

## 3. Public Source Material & Demonstration Content

- Only public information and explicitly labelled fictional demonstration data will be used in `demo/`.
- Any public source documents included later must retain appropriate attribution and must not be represented as licensed under this project's MIT License unless compatible and explicitly noted.

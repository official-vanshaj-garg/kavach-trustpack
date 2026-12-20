# KAVACH TrustPack

> **When connectivity disappears, trust shouldn't.**

KAVACH TrustPack is an offline-first, single-laptop knowledge workspace built for **AWS Winter Hacks 2026**. A reviewer imports digitally signed winter-preparedness packages. KAVACH rejects altered, untrusted, expired or older versions, and a reader can search the current guidance they are allowed to see, with exact cited passages. **AWS Cedar** decides every protected action on the backend.

> [!NOTE]
> Independent student prototype, inspired by the welfare of people serving away from home in winter. It is **not** an official or military application. It uses only adapted public guidance and clearly labelled fictional content. A signature identifies the demo publisher; it does not prove factual accuracy or government endorsement. This is a reference aid, not a live warning or medical service.

## What works today

Verified on the integration branch (`feat/i6-integration`); see [results](docs/results.md).

| Capability | How |
| --- | --- |
| Signed packages | `.kavach` JSON envelope, Ed25519 over exact payload bytes, SHA-256 per document, trusted publisher registry with scope, expiry and monotonic versions |
| Atomic storage | SQLite + FTS5, `BEGIN IMMEDIATE` activation, superseded versions never searchable, rejected bytes never stored |
| Real AWS Cedar | Official `cedar-policy-cli` 4.16.0 decides `ImportPack`, `ListPacks`, `ViewPack`, `QueryPack` and `ViewAudit`. Any engine error, timeout or unexpected output fails closed (503) |
| Local accounts | Argon2id, server-side sessions, HttpOnly SameSite=Strict cookie, CSRF token, exact `127.0.0.1:8000` Host/Origin |
| Search and Ask | Deterministic FTS5 over only verified, current, Cedar-permitted documents; exact excerpts with citations `C1…Cn`. Results are rechecked against a fresh snapshot before release |
| Audit | Reviewer-only log of accepted, rejected and denied actions with reason codes and determining Cedar policy IDs |

**Honest limits.**
- **AI is source-only.** Ask returns the cited source passages (`mode: "sources"`), not generated text. Local Gemma selection via Ollama exists in `local_ai.py` but is disabled by default, and no offline model run was verified for this release.
- **Frontend not rebuilt for this branch.** The React UI (`frontend/`) builds with `npm ci && npm run build` and is served by FastAPI from `frontend/dist`. It was built and browser-tested in independent review of its own branch, but has not been rebuilt against this integrated backend. The Developer B laptop has npm blocked by machine policy.
- **Platform testing.** Tested on macOS arm64. Windows was verified for the Cedar installer and earlier branches only.

## Quick start

Run everything from the repository root. Internet is needed once, for setup; runtime is loopback-only.

**macOS / Linux**

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python scripts/install_cedar.py          # official Cedar 4.16.0, checksum-verified
cp .env.example .env                                # then set KAVACH_CEDAR_BIN=./tools/cedar/cedar
.venv/bin/python -m scripts.init_demo               # prompts for two local demo passwords
.venv/bin/python -m scripts.make_fixtures           # signs demo packs into demo/signed/
(cd frontend && npm ci && npm run build)            # optional UI; needs Node 22 and npm
.venv/bin/python -m uvicorn backend.app.main:create_production_app --factory --host 127.0.0.1 --port 8000
```

**Windows (PowerShell)**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
.\.venv\Scripts\python.exe scripts\install_cedar.py
Copy-Item .env.example .env                          # then set KAVACH_CEDAR_BIN=./tools/cedar/cedar.exe
.\.venv\Scripts\python.exe -m scripts.init_demo
.\.venv\Scripts\python.exe -m scripts.make_fixtures
cd frontend; npm ci; npm run build; cd ..
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:create_production_app --factory --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000** (use exactly this address; `localhost` is rejected by design). Accounts are `demo-reviewer` and `demo-reader` with the passwords you chose. `init_demo` never resets an existing database unless you pass `--reset --yes`. Every server restart requires a new login.

## Demo walkthrough

These are the expected outcomes, all observed through the live API (see [results](docs/results.md)):

1. **Reviewer** imports `winter-public-v1.kavach`, then `winter-public-v2.kavach` → 201, all six checks passed. v2 is current.
2. Import `tampered-v3.kavach` → 422 `BAD_SIGNATURE`. v2 stays current. Replaying v1 → 409 `VERSION_ROLLBACK`.
3. Import `reviewer-training-v1.kavach` (reviewer-only, contains marker `KAVACHFROSTCANARY42`).
4. Ask "What spare item is in the winter kit?" → cited v2 passages.
5. **Reader** tries to import → 403 `POLICY_DENIED` from real Cedar. The reader sees only the public pack; searching `KAVACHFROSTCANARY42` returns nothing; the audit page is denied.
6. Restart the server → packs persist, old sessions are rejected.

## AWS Cedar integration

The policies are in [`backend/policies/policy.cedar`](backend/policies/policy.cedar), validated against [`schema.cedarschema`](backend/policies/schema.cedarschema) at startup. The backend builds every principal, action and resource itself: the user's role from the session, and each pack's `access`, `active` and `valid` from live trust checks. It runs the pinned CLI per request without caching and parses only its exact verified output. Readiness requires a real ALLOW and a real DENY at startup. There is no hardcoded role-check fallback.

| Action | Reader | Reviewer |
| --- | --- | --- |
| ImportPack, ViewAudit | Deny | Allow |
| ListPacks | Allow | Allow |
| ViewPack, QueryPack: current valid public pack | Allow | Allow |
| ViewPack, QueryPack: reviewer-only pack | Deny | Allow |
| ViewPack, QueryPack: inactive or invalid pack | Deny (`deny-invalid` forbid) | Deny (`deny-invalid` forbid) |

## Tests

```bash
.venv/bin/python -m pytest backend/tests -q
```

The suite has 425 backend tests, including real-Cedar, real-SQLite, signed-package and end-to-end HTTP tests. The Cedar tests fail rather than skip if the CLI is missing. Frontend tests run with `cd frontend && npm test`.

## Architecture

`React (bundled)` → `FastAPI on 127.0.0.1:8000` → `session + CSRF` → `real Cedar per action` → `verified current SQLite/FTS5` → `exact cited excerpts` → `fresh recheck` → `browser`. Publisher signing is a separate offline CLI (`scripts/make_fixtures.py`). See [`docs/architecture.md`](docs/architecture.md), [`docs/contracts.md`](docs/contracts.md) and [`docs/security.md`](docs/security.md).

## Security model and limitations

A local OS administrator can change the database, clock, policies or binaries. A stolen signing key can sign content, and there is no online revocation. The audit log is local and not tamper-proof. Plain loopback HTTP has no TLS, and shared BM25 statistics are a residual ranking side channel. There has been no penetration test or accreditation. See [`SECURITY.md`](SECURITY.md).

## Team and AI assistance

- **Vanshaj Garg (Developer A):** foundation, chunking, retrieval, local AI, corpus, authentication and HTTP boundary.
- **Jaineesh Patel (Developer B):** shared models and config, AWS Cedar policies and adapter, Cedar installer, I6 protected API integration.
- **Nish:** SQLite storage, TrustPack verification, audit, publisher tooling and the React frontend.

AI coding assistants were used during development, including GitHub Copilot. All changes were reviewed by the team and verified by running the tests and commands shown in this repository.

## Licence

Original code is MIT licensed ([`LICENSE`](LICENSE)). Third-party dependencies, public source material and model weights keep their own terms ([`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)). Demo documents are short paraphrases of public guidance from the India Meteorological Department (Dos and Don'ts for Cold Wave) and the National Centre for Disease Control (Ladakh State Action Plan on Climate Change and Human Health), plus labelled fictional content. Each signed document carries its source name and URL. Paraphrases are not official quotations.

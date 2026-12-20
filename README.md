# KAVACH — Field Companion

> **When connectivity disappears, trust shouldn't.**

KAVACH is a winter preparedness companion for one laptop, built for **AWS Winter Hacks 2026**. Reviewers install digitally signed knowledge packages called TrustPacks. KAVACH rejects altered, untrusted, expired or older versions, and a reader can search the current guidance they are allowed to see, with exact cited passages. **AWS Cedar** decides every protected action on the backend.

> [!NOTE]
> The Indian Air Force’s public [iDEX DISC 9 smartphone security challenge, problem 12](https://idex.gov.in//challenges-cpt/241) inspired this independent student prototype. Its scope is access to winter guidance on a local computer. It carries no official endorsement and makes no claim to meet the full challenge. A signature establishes provenance and integrity. Factual accuracy, live warnings and medical advice are outside that guarantee.

## Using Field Companion

- **Home** shows current authorized collections in Knowledge Watch. Open the account menu for your local role and fictional demo profile. BAAZ (बाज़) and DHRUV (ध्रुव) are display names only. AWS Cedar evaluates the real account.
- **Field Guide** opens a knowledge passport with publisher, version, access, expiry and signed documents. **Find Guidance** returns source passages. Choose **Inspect source** to see the evidence receipt and citation offsets.
- **My Readiness** reads the fictional practice checklist from the authorized winter v1 or v2 TrustPack. Checkbox progress lives in memory and clears on sign-out, reload or a checklist change. Unrecognized formats link back to Field Guide.
- **Manage Updates** and **Activity History** are reviewer tools. At phone width, open **More** for these tools and sign-out. The responsive view runs in the local browser. There is no Android deployment or LAN listener.

## What works today

The [integration results](docs/results.md) document the earlier TrustPack release. The frontend here uses the same backend contracts.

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
- **Frontend.** Icons and the mountain illustration are local assets. Build with Node 22 as in CI, or skip the npm step by downloading `frontend-dist` from a successful [release-check run](https://github.com/official-vanshaj-garg/kavach-trustpack/actions/workflows/release-check.yml) for the exact commit shown by `git rev-parse HEAD`. In a fresh checkout, extract the ZIP into `frontend/dist/` so it contains `index.html` and `assets/` directly. GitHub requires sign-in and retains the artifact for three days.
- **Platform testing.** The integrated backend was exercised on macOS and Windows. The Field Companion UI was exercised in Chrome on Windows at 1280×720 and 390×844. Before recording, repeat the disconnected walkthrough below on the exact release build.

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

Use one set of signed files for the walkthrough. Regenerating a version changes its timestamps and can cause a version conflict.

1. **Reviewer** imports `winter-public-v1.kavach`, then `winter-public-v2.kavach` → 201, all six checks passed. v2 is current.
2. Import `tampered-v3.kavach` → 422 `BAD_SIGNATURE`. v2 stays current. Replaying v1 → 409 `VERSION_ROLLBACK`.
3. Import `reviewer-training-v1.kavach` (reviewer-only, contains marker `KAVACHFROSTCANARY42`).
4. In **Find Guidance**, ask “Which item was added to the fictional v2 checklist?” and inspect the passage about the spare torch battery.
5. **Reader** import through the HTTP integration test → 403 `POLICY_DENIED` from real Cedar. The reader sees only the public pack; searching `KAVACHFROSTCANARY42` returns nothing; the audit page is denied.
6. Restart the server → packs persist, old sessions are rejected.

For offline proof, complete setup first. On the recording laptop, disconnect internet interfaces, restart the server, open the exact loopback address and repeat the walkthrough with local files. External source links need connectivity. The local service indicator reports database and Cedar checks only.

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

The Windows run passed 432 backend tests with real Cedar, SQLite and signed packages. In `frontend/`, run `npm ci`, `npm run typecheck`, `npm test` (21 tests) and `npm run build`. GitHub Actions runs both suites in [release-check](.github/workflows/release-check.yml).

## Architecture

`React (bundled)` → `FastAPI on 127.0.0.1:8000` → `session + CSRF` → `real Cedar per action` → `verified current SQLite/FTS5` → `exact cited excerpts` → `fresh recheck` → `browser`. Publisher signing is a separate offline CLI (`scripts/make_fixtures.py`). See [`docs/architecture.md`](docs/architecture.md), [`docs/contracts.md`](docs/contracts.md) and [`docs/security.md`](docs/security.md).

## Security model and limitations

A local OS administrator can change the database, clock, policies or binaries. A stolen signing key can sign content, and there is no online revocation. The audit log is local and not tamper-proof. Plain loopback HTTP has no TLS, and shared BM25 statistics are a residual ranking side channel. There has been no penetration test or accreditation. See [`SECURITY.md`](SECURITY.md).

## Team and AI assistance

- **Vanshaj Garg (Developer A):** foundation, chunking, retrieval, local AI, corpus, authentication and HTTP boundary.
- **Jaineesh Patel (Developer B):** shared models and config, AWS Cedar policies and adapter, Cedar installer, I6 protected API integration.
- **Nish:** SQLite storage, TrustPack verification, audit, publisher tooling and the React frontend.

The team used GitHub Copilot, ChatGPT, Codex and Antigravity for development and review. The app runs independently of these tools.

## Licence

Original code is MIT licensed ([`LICENSE`](LICENSE)). Third-party dependencies, public source material and model weights keep their own terms ([`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)). Demo documents are short paraphrases of public guidance from the India Meteorological Department (Dos and Don'ts for Cold Wave) and the National Centre for Disease Control (Ladakh State Action Plan on Climate Change and Human Health), plus labelled fictional content. Each signed document carries its source name and URL. Paraphrases are not official quotations.

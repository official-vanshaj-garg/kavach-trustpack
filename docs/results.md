# Test & Evaluation Results

Every value below was observed on **20 December 2026 (IST)** on the integration branch `feat/i6-integration` (I6 commit `3c228f6`). Nothing here is estimated.

**Environment:** macOS 26.7.3, Apple M4 Pro (arm64), 48 GiB RAM, Python 3.12.16, SQLite 3.55.0 with FTS5, official `cedar-policy-cli 4.16.0` installed by `scripts/install_cedar.py`.

Branch composition: `main` @ `c217dd4`, plus PR #5 @ `dce03f8` (storage/trust/audit), #9 @ `741729e` (frontend), #10 @ `8a8cd56` (Cedar installer and docs) and #11 @ `d969ddc` (deterministic Cedar timeout test), plus the I6 protected API.

## Automated tests (`pytest`)

| Scope | Command | Result |
| --- | --- | --- |
| `main` @ `c217dd4` baseline | `.venv/bin/python -m pytest backend/tests -q` | 318 passed |
| Combined #5 + #9 + #10 + #11, before I6 | same | 403 passed |
| With I6 | same | **425 passed**, 1 Starlette/httpx deprecation warning |
| I6 end-to-end only | `pytest backend/tests/integration/test_i6_workspace.py -q` | 22 passed |

The I6 tests use real HTTP (FastAPI TestClient on `http://127.0.0.1:8000`), real SQLite, packs signed by `scripts/make_fixtures.py` and the real Cedar binary. They cover:

- readiness;
- JSON 404 for unknown API paths;
- no-session rejection before any Cedar call;
- the full reviewer workflow and every negative fixture;
- reader denial and filtering, including the canary;
- reader ImportPack denied **before** multipart parsing;
- CSRF and Origin rejection;
- strict request bodies;
- the oversized upload limit;
- malformed and extra multipart fields;
- Cedar engine failure → 503 with no data;
- stale results (409) on supersession and on a growing eligible set;
- restart persistence with forced re-login;
- fail-closed startup without a trust registry;
- same-origin static hosting.

**Mutation checks.** Each I6 safety property was removed in turn, and in every case at least one test failed (then restored):
- no QueryPack filter → 2 failures;
- multipart parsed before ImportPack → 1;
- no eligible-set stale check → 1;
- no ViewPack on list → 1;
- Cedar error treated as allow → 1.

### Continuous integration (GitHub Actions `release-check`, Ubuntu, commit `6899f1f`)

| Job | Result |
| --- | --- |
| Backend: `pip install -r requirements.lock`, `scripts/install_cedar.py`, `pytest backend/tests -q` | 425 passed with the real Linux x86_64 Cedar 4.16.0 binary |
| Frontend (Node 22): `npm ci`, `npm run typecheck`, `npm test`, `npm run build` | typecheck clean, 15 tests in 3 files passed, Vite built 1602 modules |

`npm ci` reports 6 advisories (3 moderate, 3 critical) in development-only tooling. The production dependency audit was previously zero (handover UI-R08). Development servers are not used at runtime.

## Live server walkthrough

`uvicorn backend.app.main:create_production_app --factory --host 127.0.0.1 --port 8000` after `scripts.init_demo` and `scripts.make_fixtures`, driven with `curl`:

| Step | Observed |
| --- | --- |
| `GET /api/v1/health` | 200 `db: true, cedar_ready: true, ai_ready: false, model: gemma4:e2b` |
| Reviewer imports v1, v2, reviewer-training v1 | 201 `ACCEPTED`, all six checks `passed` |
| Tampered v3 | 422 `BAD_SIGNATURE`, signature `failed`, the rest `not_evaluated` |
| Replay v1 | 409 `VERSION_ROLLBACK` |
| v2 again | 200 `ALREADY_INSTALLED`, activation `not_evaluated` |
| bad-hash, unknown-key, expired | 422 `HASH_MISMATCH`, `UNKNOWN_KEY`, `EXPIRED` |
| Reviewer `GET /packs` | public v2 (6 docs) and reviewer-training v1 (1 doc) |
| Reviewer search `KAVACHFROSTCANARY42` | 1 hit, "Fictional reviewer note" |
| Reviewer ask | `mode: sources`, `model: null`, 4 cited passages |
| Reviewer audit | events with `policy_id: workspace-reviewer`; cursor pagination |
| Reader import v2 | 403 `POLICY_DENIED` (real Cedar) |
| Reader audit | 403 `POLICY_DENIED` |
| Reader `GET /packs` | public v2 only |
| Reader documents of reviewer pack | 404 `NOT_FOUND` |
| Reader search canary | 0 occurrences in the response |
| Reader ask "spare battery" | `sources`, 3 citations, all from v2 |
| Audit rows for reader | `ImportPack denied POLICY_DENIED NULL`, `ViewAudit denied POLICY_DENIED NULL` |
| Restart server | old cookie → 401; new login → both packs still current |
| `Host: localhost:8000` or `X-Forwarded-For` | 403 |
| Listening sockets | `127.0.0.1:8000` only |

## Browser walkthrough (built UI served by FastAPI at `http://127.0.0.1:8000/`)

The CI-built `frontend/dist` artifact from the same branch was served by `create_production_app` and driven in Chromium:

| Screen | Observed |
| --- | --- |
| Sign in (reviewer) | Overview shows `SQLite DB: Ready`, `AWS Cedar: Ready`, `Local AI: Unavailable`, `reviewer-01 · reviewer`, 5 tabs |
| Import | v1, v2 and reviewer-training v1 `ACCEPTED` with every check Passed. Tampered v3 shows `BAD_SIGNATURE`, signature Failed and the other checks Not evaluated, "not activated"; v2 remains in "Active Packages After Operation" |
| Library (reviewer) | search `KAVACHFROSTCANARY42` → 1 result "C1 · Fictional reviewer note", both packs listed |
| Ask (reviewer) | "Source-only fallback (gemma4:e2b unavailable)", "AI answer unavailable. Verified sources only.", 4 cited v2/v1 passages with IMD/NCDC source names |
| Audit | rows for ACCEPTED ×3 and BAD_SIGNATURE with `policy_id` `workspace-reviewer` and request IDs |
| Sign out → sign in (reader) | tabs Overview, Library and Ask only; server session table holds only the reader session |
| Library (reader) | only the public v2 pack; canary search → "Search Results (0)"; canary absent from the page |
| Direct API from the reader's browser session | `POST /packs/import` → 403 `POLICY_DENIED`; `GET /audit` → 403 |

## Latency (perf_counter, same machine)

| Measure | Result | Target (blueprint §04) |
| --- | --- | --- |
| Cedar `ImportPack` decision, 5 allow + 5 deny, real CLI | median 13.6 ms, max 23.7 ms (n=10) | — |
| Import end to end (HTTP, Cedar, verify, commit) for 4.2 KB, 4.3 KB and 1.1 KB packs | median 35.7 ms, max 37.1 ms (n=3) | < 2 s |
| Search end to end (HTTP, per-pack Cedar, FTS, fresh release) over 7 current documents / 7 FTS rows | median 67.5 ms, max 79.7 ms (n=10) | < 1 s |

## Not measured or not claimed

- **Local AI:** the release runs source-only (`ai_ready: false`). No Gemma latency or grounding results are claimed.
- **Offline with network interfaces disabled:** not yet recorded on this branch. The runtime makes no external calls by design, and only loopback listeners were observed.
- **Windows:** this branch is untested on Windows.

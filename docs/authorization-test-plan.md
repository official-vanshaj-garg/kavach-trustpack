# I6 end-to-end authorization test scenarios

**Status: planned, not implemented.** These scenarios define what the I6 protected-API integration must prove through real HTTP requests. Nothing here has been run yet. Record actual results in [results.md](results.md) only after the tests exist and pass.

Scope covers blueprint §20 T20–T29 plus the access and stale-result parts of T30–T35 and T42–T46. It relies on [contracts.md](contracts.md) §4–§6, the merged Cedar adapter (`backend/app/services/cedar.py`, PR #2), the HTTP boundary (PR #8) and the storage, trust and audit services (PR #5).

## Harness

- `fastapi.testclient.TestClient(app, base_url="http://127.0.0.1:8000")`. Send `Origin: http://127.0.0.1:8000` on every POST and `X-CSRF-Token` (from login) on every POST except login. This matches the exact Host/Origin rules in `http_security.py`.
- **Real Cedar**: `KAVACH_CEDAR_BIN` points to the installed 4.16.0 binary (`scripts/install_cedar.py --verify`). Use the repository `policy.cedar` and `schema.cedarschema`, with no mock decisions in any allow/deny assertion.
- **Real SQLite** in `tmp_path`, migrated by PR #5's `db.py`, with two demo accounts (`reader-01`/reader and `reviewer-01`/reviewer). Packs are generated locally by `make_fixtures.py` with a test key and imported through the API, not inserted directly.
- **Injected UTC clock** for expiry scenarios. **Stub model** only for deterministic AI failure and timing cases. The stub records every prompt so tests can assert what it never received.
- **Cedar call spy**: wrap the real `CedarAuthorizer.authorize` with a counter that records `(principal.id, action, resource.id)` and then calls through. It proves which checks ran, in what order, and that nothing is cached.
- **Engine-failure injection**: either a missing `KAVACH_CEDAR_BIN`, or the portable `subprocess.run` double from `test_cedar.py` (timeout, malformed output, ALLOW with an error line). Never a Python role check.

## Fixture state

| Pack | Collection | Version | Access | State |
| --- | --- | --- | --- | --- |
| P1 | `winter-public` | 1 | public | superseded after P2 |
| P2 | `winter-public` | 2 | public | current |
| PR | `reviewer-training` | 1 | reviewer | current; contains canary `DEMO-REVIEWER-NOTE-42` and a unique heading |

Cedar resources are built as `CedarPack(publisher, collection, version, access, active, valid)`. `active` means the current pointer and version match. `valid` means read-time trust (signature, digest, registry key enabled, time) passes. Both come from PR #5 services, never from the request.

## A. Workspace actions (ImportPack, ListPacks, ViewAudit)

| ID | Actor and request | Expected | Must also hold |
| --- | --- | --- | --- |
| A1 | No session: `GET /packs`, `GET /audit`, `POST /search`, `POST /ask`, `POST /packs/import` | 401 `AUTH_REQUIRED` | Cedar spy records 0 calls; no audit content leaked |
| A2 | Reader `POST /packs/import` with a **malformed** file | 403 `POLICY_DENIED` (not 400) | Proves ImportPack is checked before multipart parsing. No `error.checks`. No pack, document, chunk or FTS rows. One audit row: action `ImportPack`, outcome `denied`, `policy_id` NULL |
| A3 | Reviewer imports P1, then P2 | 201, then 201 | Audit rows `ACCEPTED` with `policy_id = "workspace-reviewer"` |
| A4 | Reader `GET /audit` | 403 `POLICY_DENIED` | Reviewer gets 200 with descending IDs and no raw payloads |
| A5 | Reader and reviewer `GET /packs` | 200 for both | Spy: one `ListPacks`, then one `ViewPack` per candidate pack |

## B. Pack visibility and retrieval (ViewPack, QueryPack)

| ID | Actor and request | Expected | Must also hold |
| --- | --- | --- | --- |
| B1 | Reader `GET /packs` | 200 with P2 only | PR absent; no denied totals or counts. Reviewer sees P2 and PR |
| B2 | Reader `GET /packs/{PR}/documents` and `GET /packs/999999/documents` | 404 `NOT_FOUND` for both | Bodies identical apart from `request_id` (no existence oracle) |
| B3 | Reader `POST /search {"query":"DEMO-REVIEWER-NOTE-42"}` | 200 `hits: []` | Canary and PR heading absent from the whole response |
| B4 | Reader `POST /search` with `pack_id` = PR | 404 `NOT_FOUND` | FTS never queried for PR |
| B5 | Reader `POST /ask` with a neutral question matching both P2 and PR | 200 | Stub prompt contains P2 evidence only. No canary, PR title or PR count |
| B6 | Reader `POST /ask` matching **only** PR | 200 `no_evidence` | Stub model called 0 times |
| B7 | Reviewer `POST /search {"query":"DEMO-REVIEWER-NOTE-42"}` | 200 with a PR hit | Positive control proving B3 is a policy denial, not a missing fixture |
| B8 | Either role `GET /packs/{P1}/documents` after P2 | 404 | Cedar `deny-invalid` (active=false); search returns P2 only |
| B9 | Clock moved past P2 `expires_at` | P2 unlisted, 404 on documents, `no_evidence` | No fallback to P1 (no downgrade) |
| B10 | Registry key disabled after import | Same as B9 | `valid=false` comes from the live registry, not a stored flag |

## C. Cedar failure is fail-closed (T26–T29)

| ID | Injection | Expected | Must also hold |
| --- | --- | --- | --- |
| C1 | Missing binary at startup | `GET /health` 503 with `cedar_ready: false` | Every protected route returns 503 `CEDAR_ERROR`, never 200 or an empty list |
| C2 | Engine timeout during `POST /search` | 503 `CEDAR_ERROR` | Retrieval not called; no partial hits |
| C3 | `QueryPack` fails for one of two candidate packs | 503 for the whole request | Results from the other pack are not returned |
| C4 | Policy causing ALLOW plus `error while evaluating policy` | 503 `CEDAR_ERROR` | Adapter rejects the output (real binary, as in `test_cedar.py`) |
| C5 | Engine failure on `POST /packs/import` | 503 | No rows written; audit `reason_code` is `CEDAR_ERROR`; `safe_detail` has no CLI diagnostics or paths |
| C6 | Policy file fails strict validation at startup | Not ready, 503 | `validate()` failure blocks readiness instead of being logged and ignored |

## D. Identity and request integrity

| ID | Attempt | Expected |
| --- | --- | --- |
| D1 | Reader adds `role=reviewer` in JSON body, query string, a custom header or a second cookie | Still denied; spy shows principal `reader-01` with role `reader` from the session row |
| D2 | Reader `POST /packs/import` without `X-CSRF-Token`, or with a wrong Origin or Host | 403 `REQUEST_REJECTED`; Cedar spy records 0 calls |
| D3 | User's role changed or account disabled in DB between requests | Next request uses the new role, or returns 401 for a disabled account; no stale role |
| D4 | Two requests in a row | Cedar invoked for both (no decision cache) |

## E. Release revalidation during inference (T46, joint with Developer A)

The stub model blocks until the test releases it. While it waits, apply one change, then release.

| ID | Change while waiting | Expected |
| --- | --- | --- |
| E1 | Import P3 (supersedes P2) | 409 `RESULT_STALE`, no citations |
| E2 | P2 expires (clock) or key disabled | 409, no citations |
| E3 | Reader's session expires or logs out | 401 |
| E4 | User disabled | 401 |
| E5 | Cedar fails on the release recheck | 503 `CEDAR_ERROR`, not the cached result |

## Audit `policy_id` representation

`Decision.policy_ids` is a tuple, and `audit_events.policy_id` is one nullable TEXT column. PR #5's `format_policy_ids` stores determining IDs comma-joined, so the API layer passes `decision.policy_ids` directly. Cedar policy IDs match `[A-Za-z0-9_-]+`, so a comma cannot be ambiguous. A deny with no determining policy stores NULL. Assertions:

- Reviewer ImportPack allow → `"workspace-reviewer"`.
- Reader ImportPack deny → NULL.
- Forbid-determined deny (inactive pack) → `"deny-invalid"`.
- Multiple determining policies → all IDs, in a deterministic order (see the PR #5 review note on sorting).

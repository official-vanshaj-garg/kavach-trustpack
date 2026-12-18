# I5 standalone HTTP authentication boundary

The four routes below are the entire application surface. The default
`backend.app.main:app` has no storage or authentication factory. Importing it
opens no database and provisions no users. Its authentication routes and health
check return 503 for otherwise valid requests. An explicitly composed test
application can authenticate against isolated storage. Full readiness stays false.

## Composition and startup

`create_app(*, auth_factory=None, settings=None) -> FastAPI` accepts a synchronous
`Callable[[Settings], AuthService]`. For an existing approved connection factory
and settings, the composition is

```python
from backend.app.auth import AuthService
from backend.app.main import create_app

application = create_app(
    settings=settings,
    auth_factory=lambda config: AuthService(connect, config),
)
```

The caller supplies `connect` and `settings`. No production factory ships in I5.
Supply fresh SQLite connections outside a transaction, with tuple-compatible
rows. AuthService owns and closes these connections and enables foreign keys.
The storage owner configures WAL where supported. Use the same settings for
session duration and cookie lifetime.

The lifespan in `backend/app/main.py:create_app` constructs one service, then
calls `invalidate_all_sessions()` once. It publishes the service on app state
only after the transaction succeeds. Construction or invalidation failure aborts
startup with a sanitized error. A missing factory, skipped lifespan or shutdown
leaves the service unavailable. Synchronous service calls run in worker threads.
A restart requires login again. Invalidate all sessions before accepting traffic
after any process-key rotation. Throttle state is process-local and resets on restart.

Run one worker with lifespan enabled, no proxy trust and no access logging of
request targets. This command starts the diagnostic app only.

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --workers 1 --lifespan on --no-proxy-headers --no-access-log
```

## HTTP contract

Use relative URLs under `/api/v1`. Every response carries a fresh server-generated
`X-Request-ID` and `Cache-Control: no-store`. JSON responses repeat that ID as
`request_id`. Login and me explicitly construct `data` containing only
`user: {id, role}` and `csrf_token`. Never serialize the complete LoginResult.

| Method and path | Behavior |
|---|---|
| POST `/auth/login` | Send exactly two nonempty JSON strings, `username` and `password`. On 200, store the new cookie in the browser. The service rotates a prior cookie transactionally. Failed login does not replace it. |
| GET `/auth/me` | On 200, return the current identity and the same CSRF token. No refresh of cookie or absolute expiry. |
| POST `/auth/logout` | Validate session and CSRF, then revoke. Only successful revocation clears the cookie and returns an empty 204. |
| GET `/health` | Always 503 `STORAGE_ERROR` in I5. Authentication tables cannot establish production database readiness. |

Exactly one Host must equal `127.0.0.1:8000`. Only GET may omit Origin.
Require exactly `http://127.0.0.1:8000` whenever Origin is present, including
on login. Reject duplicates, aliases, `Forwarded` and `X-Forwarded-*` before
routing or consuming credentials. No permissive CORS, debug handlers, public
OpenAPI, trailing-slash redirects or SPA fallback. Keep Vite coordination separate.

The host-only `kavach_session` cookie uses HttpOnly, SameSite=Strict,
Path=/api/v1 and Max-Age equal to 60 times `Settings.session_minutes` (3600
by default). Clear it with the same scope. Loopback HTTP omits Secure and
provides no TLS encryption. Secure is set for direct HTTPS ASGI requests.
A future TLS deployment also needs a separately approved exact HTTPS origin.
Never infer scheme from forwarded headers.

### Error handling and I5 decisions for review

JSON failures carry `error: {code, message}` and no data. Error text is fixed.
No request body, credentials, session secrets, SQL, paths or raw exception
diagnostics belong in responses or logs.

- Accept UTF-8 application/json, optionally with charset=utf-8. Reject encoded
  bodies and ambiguous framing. Cap login at 16 KiB of actual bytes, counting
  chunks before buffering, independently of upload limits. Oversize gives
  413 `PAYLOAD_TOO_LARGE`. Malformed transport, JSON or duplicate keys give
  400 `INVALID_REQUEST`. Field errors give 422 `INVALID_REQUEST`. Enforce
  256 username and 1024 password UTF-8 bytes without normalization.
- Use 401 `INVALID_CREDENTIALS` for generic login failure, 401 `AUTH_REQUIRED`
  for missing or invalid sessions and 429 `RATE_LIMITED` for throttling.
  Reject duplicate session cookies and comma-folded cookie fields as ambiguous.
  A session lost between logout validation and revocation gives 401 without
  clearing the cookie. Rejected CSRF leaves the session intact.
- Authority and CSRF failures give 403 `REQUEST_REJECTED`. Unknown routes give
  404 `NOT_FOUND`. Wrong methods use 405 `INVALID_REQUEST` with Allow after
  authority checks. Storage failure gives 503 `STORAGE_ERROR`. Unexpected
  failures before response start give 500 `INTERNAL_ERROR`. A transport error
  after response start cannot send a replacement envelope.

## Dependencies and integration gates

Use `Depends(current_session)` from `backend.app.api` for a resolved
`SessionInfo`. Use `Depends(protected_mutation)` for an `AuthenticatedUser`
after validation of exactly one `X-CSRF-Token` header against the current
cookie. All protected POSTs require it, including future search and ask.
Neither dependency grants workspace access.

After PR #5 and PR #2, extend the lifespan **before publishing readiness**.

1. Nish supplies the reconciled production storage, migrations and connection
   factory. Preserve PR #7 authentication. Provision demo accounts separately
   with `hash_password()` and integrate sanitized audit events.
2. Jaineesh supplies actual Cedar validation and availability checks. Keep
   protected operations unavailable on dependency failure.
3. Invalidate sessions successfully before accepting requests. Establish full
   readiness only with working production storage and Cedar. Health must prefer
   storage failure, then Cedar failure. AI alone can degrade without blocking
   readiness once those gates pass.
4. Require verified current TrustPacks, real per-resource Cedar decisions and
   fresh state checks before releasing results. No workspace routes ship here.

For Nish's frontend, send credentials only to login. Let the browser manage the
HttpOnly cookie. Never put the raw session token in browser storage. Keep the
CSRF token in runtime memory, recover it through me and send it in the protected
POST header. Clear local identity and CSRF state on successful logout or session
loss. On 401 prompt for login or show generic credential failure. On 403 stop
the action. Back off on 429 and show unavailability on 503.

## Verification

The integration suite uses TestClient lifespan contexts, real Argon2id,
the I4 two-table schema in temporary SQLite files, controlled clocks and raw
ASGI inputs for duplicate headers and streams. It requires no production
database, browser, Cedar executable, Ollama or network service.

Observed on Python 3.12.13 at foundation `8f30774` with I5 applied, using
`.\.venv\Scripts\python.exe -m pytest` from the repository root.

| Arguments | Result |
|---|---|
| `backend/tests -q` before I5 | 241 passed in 18.91s |
| `backend/tests/integration/test_http_auth.py -q` | 20 passed in 7.02s |
| `backend/tests/unit/test_auth.py -q` | 45 passed in 14.75s |
| `backend/tests -q` after I5 | 261 passed in 22.66s |
| `backend/tests/integration/test_http_auth.py -q --cov=backend.app.main --cov=backend.app.api --cov=backend.app.http_security --cov-report=term-missing` | 20 passed in 8.99s, all 200 statements covered |

The pinned Starlette TestClient emits one HTTPX deprecation warning on runs
that import it. Dependencies remain unchanged. Statement coverage does not
demonstrate end-to-end browser, network, production storage or Cedar security.

### HTTP-R01 review closure

The reviewed implementation at `50a8b85` covered 67 of 68 HTTP branches.
One additional integration test confirms that unrelated cookies before or after
the session cookie preserve the same identity and CSRF token. Unrelated cookies
alone return 401 `AUTH_REQUIRED`. Duplicate rejection remains unchanged.

Final verification passed 21 HTTP tests, 45 authentication unit tests and 262
backend tests overall. With `--cov-branch`, the three HTTP modules covered
200/200 statements and 68/68 branches. No production code changed.

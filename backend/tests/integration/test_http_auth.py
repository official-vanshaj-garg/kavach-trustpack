"""I5 uses the reviewed I4 schema and service, with no external dependencies."""

import asyncio
import json
import sqlite3
import threading
from contextlib import closing
from datetime import timedelta
from http.cookies import SimpleCookie

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.app import auth, main
from backend.app.api import router
from backend.app.config import Settings
from backend.app.http_security import SecurityBoundary
from backend.tests.unit.test_auth import Clock, _SCHEMA

HOST = "127.0.0.1:8000"
ORIGIN = "http://" + HOST
LOGIN = "/api/v1/auth/login"
ME = "/api/v1/auth/me"
LOGOUT = "/api/v1/auth/logout"
HEALTH = "/api/v1/health"
COOKIE = "kavach_session"
PASSWORD = "  synthetic-e\u0301 ' 😀  "
CREDENTIALS = {"username": "Reader", "password": PASSWORD}
RAW_POST = [(b"host", HOST.encode()), (b"origin", ORIGIN.encode()), (b"content-type", b"application/json")]


@pytest.fixture(scope="module")
def encoded():
    return auth.hash_password(PASSWORD)


@pytest.fixture
def settings(tmp_path):
    return Settings(_env_file=None, KAVACH_DB=tmp_path / "isolated.sqlite3", KAVACH_SESSION_MINUTES=60)


@pytest.fixture
def db(settings, encoded):
    with closing(sqlite3.connect(settings.db_path, isolation_level=None)) as conn:
        conn.executescript(_SCHEMA)
        conn.executemany("INSERT INTO users VALUES (?, ?, ?, ?, ?)", [
            ("r-1", "Reader", encoded, "reader", 1),
            ("v-1", "Reviewer", encoded, "reviewer", 1),
            ("d-1", "Disabled", encoded, "reader", 0),
        ])
        yield conn


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def factory(db, clock):
    def build(config):
        def connect():
            conn = sqlite3.connect(config.db_path, isolation_level=None)
            conn.row_factory = sqlite3.Row
            return conn

        return auth.AuthService(connect, config, clock=lambda: clock.now, monotonic=lambda: clock.ticks)

    return build


@pytest.fixture
def app(factory, settings):
    return main.create_app(auth_factory=factory, settings=settings)


@pytest.fixture
def client(app):
    with TestClient(app, base_url=ORIGIN) as browser:
        yield browser


def check(response, status, code=None):
    assert response.status_code == status
    request_id = response.headers["X-Request-ID"]
    assert request_id and response.headers["Cache-Control"] == "no-store"
    assert "access-control-allow-origin" not in response.headers
    if status == 204:
        assert response.content == b""
        return
    assert response.headers["content-type"] == "application/json"
    body = response.json()
    assert body["request_id"] == request_id
    if code is not None:
        assert set(body) == {"request_id", "error"}
        assert set(body["error"]) == {"code", "message"}
        assert body["error"]["code"] == code and body["error"]["message"]
        assert "set-cookie" not in response.headers
        return body["error"]
    assert set(body) == {"request_id", "data"}
    return body["data"]


def login(client, username="Reader", password=PASSWORD):
    return client.post(LOGIN, json={"username": username, "password": password}, headers={"Origin": ORIGIN})


def logout(client, csrf):
    return client.post(LOGOUT, headers={"Origin": ORIGIN, "X-CSRF-Token": csrf})


def raw(app, *, headers=RAW_POST, chunks=(), method="POST", path=LOGIN):
    """Drive ASGI without automatic Host injection or transport header folding."""
    messages = []
    stream = iter(chunks)

    async def receive():
        chunk, more = next(stream)
        return {"type": "http.request", "body": chunk, "more_body": more}

    async def send(message):
        messages.append(message)

    scope = {
        "type": "http", "method": method, "path": path, "raw_path": path.encode(),
        "scheme": "http", "http_version": "1.1", "headers": headers,
        "query_string": b"", "server": ("127.0.0.1", 8000),
    }
    asyncio.run(app(scope, receive, send))
    start, *body = messages
    return httpx.Response(start["status"], headers=start["headers"],
                          content=b"".join(message["body"] for message in body))


def assert_cookie(response, age):
    cookie = SimpleCookie(response.headers["set-cookie"])[COOKIE]
    assert cookie["httponly"] and cookie["samesite"].lower() == "strict"
    assert cookie["path"] == "/api/v1" and not cookie["domain"] and not cookie["secure"]
    assert cookie["max-age"] == str(age)
    return cookie.value


@pytest.mark.parametrize("username,user_id", [("Reader", "r-1"), ("Reviewer", "v-1")])
def test_login_me_cookie_and_no_secret_logging(client, username, user_id, caplog):
    caplog.set_level("DEBUG")
    response = login(client, username)
    data = check(response, 200)
    token = assert_cookie(response, 3600)
    csrf = data["csrf_token"]
    assert token and csrf and data == {"user": {"id": user_id, "role": username.lower()}, "csrf_token": csrf}
    assert token not in response.text and token == client.cookies[COOKIE]
    for headers in ({}, {"Origin": ORIGIN, "X-Role": "admin", "X-User-ID": "spoofed"}):
        me = client.get(ME + "?role=admin", headers=headers)
        assert check(me, 200) == data and "set-cookie" not in me.headers
        assert token not in me.text
    assert all(value not in caplog.text for value in (token, csrf, PASSWORD))


def test_nondefault_duration_and_no_sliding_expiry(factory, settings, clock):
    short = settings.model_copy(update={"session_minutes": 3})
    with TestClient(main.create_app(auth_factory=factory, settings=short), base_url=ORIGIN) as client:
        assert_cookie(login(client), 180)
        clock.now += timedelta(seconds=179)
        check(client.get(ME), 200)
        clock.now += timedelta(seconds=1)
        check(client.get(ME), 401, "AUTH_REQUIRED")


def test_generic_failures_and_failed_login_preserves_cookie(client):
    info = check(login(client), 200)
    old = client.cookies[COOKIE]
    errors = [check(login(client, name, secret), 401, "INVALID_CREDENTIALS")
              for name, secret in [("Reader", "wrong"), ("Unknown", PASSWORD), ("Disabled", PASSWORD)]]
    assert errors[0] == errors[1] == errors[2]
    assert client.cookies[COOKIE] == old and check(client.get(ME), 200) == info


def test_one_throttle_survives_requests(client, clock):
    for _ in range(5):
        check(login(client, password="wrong"), 401, "INVALID_CREDENTIALS")
    check(login(client), 429, "RATE_LIMITED")
    clock.ticks += 60
    check(login(client), 200)


def test_real_rotation_and_logout_replay(client):
    first = check(login(client), 200)
    old = client.cookies[COOKIE]
    second = check(login(client), 200)
    token = client.cookies[COOKIE]
    assert token != old
    check(client.get(ME, headers={"Cookie": f"{COOKIE}={old}"}), 401, "AUTH_REQUIRED")
    check(logout(client, first["csrf_token"]), 403, "REQUEST_REJECTED")
    assert check(client.get(ME), 200) == second
    response = logout(client, second["csrf_token"])
    check(response, 204)
    assert assert_cookie(response, 0) == "" and COOKIE not in client.cookies
    check(client.get(ME, headers={"Cookie": f"{COOKIE}={token}"}), 401, "AUTH_REQUIRED")
    check(logout(client, second["csrf_token"]), 401, "AUTH_REQUIRED")


def test_identity_comes_only_from_live_session(client, db):
    check(client.get(ME, headers={"X-User-ID": "v-1", "X-Role": "reviewer"}), 401, "AUTH_REQUIRED")
    check(client.get(ME, headers={"Cookie": f"{COOKIE}=bad"}), 401, "AUTH_REQUIRED")
    check(login(client), 200)
    db.execute("UPDATE users SET role='reviewer' WHERE id='r-1'")
    assert check(client.get(ME), 200)["user"]["role"] == "reviewer"
    db.execute("UPDATE users SET enabled=0 WHERE id='r-1'")
    check(client.get(ME), 401, "AUTH_REQUIRED")


def test_unrelated_cookie_pairs_do_not_supply_or_hide_a_session(client):
    info = check(login(client), 200)
    session = f"{COOKIE}={client.cookies[COOKIE]}"
    client.cookies.clear()  # Only the explicit Cookie header may supply credentials.
    for header in (f"other=1; {session}", f"{session}; other=1"):
        assert check(client.get(ME, headers={"Cookie": header}), 200) == info
    check(client.get(ME, headers={"Cookie": "other=1; theme=dark"}), 401, "AUTH_REQUIRED")


def test_duplicate_cookie_cannot_select_or_replace_session(client, app, db):
    info = check(login(client), 200)
    cookie = f"{COOKIE}={client.cookies[COOKIE]}"
    for fields in (
        [cookie + "; " + COOKIE + "=bad"], [cookie, COOKIE + "=bad"], [cookie, cookie],
        ["other=one, kavach_session=bad; " + cookie],
    ):
        cookies = [(b"cookie", x.encode()) for x in fields]
        check(raw(app, method="GET", path=ME, headers=RAW_POST + cookies), 401, "AUTH_REQUIRED")
        check(raw(app, headers=RAW_POST + cookies, chunks=[(json.dumps(CREDENTIALS).encode(), False)]),
              401, "AUTH_REQUIRED")
    mixed = RAW_POST + [(b"cookie", cookie.encode()), (b"Cookie", b"kavach_session=other")]
    check(raw(app, method="GET", path=ME, headers=mixed), 401, "AUTH_REQUIRED")
    assert check(client.get(ME), 200) == info
    assert db.execute("SELECT count(*) FROM sessions").fetchone() == (1,)


def test_csrf_rejections_do_not_revoke_or_clear_cookie(client, app):
    first = check(login(client), 200)
    client.cookies.clear()
    second = check(login(client), 200)
    token = client.cookies[COOKIE]
    csrf = second["csrf_token"]
    check(client.post(LOGOUT, headers={"X-CSRF-Token": csrf}), 403, "REQUEST_REJECTED")
    check(client.post(LOGOUT, headers={"Origin": ORIGIN}, params={"csrf_token": "ignored"},
                      json={"csrf_token": csrf}), 403, "REQUEST_REJECTED")
    for value in ("invalid", first["csrf_token"], "A" * 43):
        check(logout(client, value), 403, "REQUEST_REJECTED")
    for key, duplicate in ((b"x-csrf-token", csrf), (b"x-csrf-token", "other"), (b"X-CSRF-Token", csrf)):
        headers = RAW_POST + [(b"cookie", f"{COOKIE}={token}".encode()),
                              (b"x-csrf-token", csrf.encode()), (key, duplicate.encode())]
        check(raw(app, headers=headers, path=LOGOUT), 403, "REQUEST_REJECTED")
    assert client.cookies[COOKIE] == token and check(client.get(ME), 200) == second


def test_logout_write_failure_and_disappearing_session(client, db, app, monkeypatch, caplog):
    csrf = check(login(client), 200)["csrf_token"]
    token = client.cookies[COOKIE]
    db.execute("""CREATE TRIGGER fail BEFORE DELETE ON sessions
                  BEGIN SELECT RAISE(ABORT, 'secret SQL database path'); END""")
    failed = logout(client, csrf)
    check(failed, 503, "STORAGE_ERROR")
    assert "secret SQL database path" not in failed.text + caplog.text
    check(client.get(ME), 200)
    db.execute("DROP TRIGGER fail")
    revoke = app.state.auth_service.revoke

    def concurrent_revoke(value):
        assert revoke(value)
        return revoke(value)

    monkeypatch.setattr(app.state.auth_service, "revoke", concurrent_revoke)
    check(logout(client, csrf), 401, "AUTH_REQUIRED")
    assert client.cookies[COOKIE] == token
    check(client.get(ME), 401, "AUTH_REQUIRED")


def test_raw_authority_checks_precede_body_and_service(client, app, monkeypatch):
    calls = []

    def unexpected(*args, **kwargs):
        calls.append(True)
        raise AssertionError

    monkeypatch.setattr(app.state.auth_service, "login", unexpected)
    monkeypatch.setattr(app.state.auth_service, "resolve", unexpected)
    host, origin, _ = RAW_POST
    invalid = [
        RAW_POST[1:], [host], RAW_POST + [host], RAW_POST + [origin],
        RAW_POST + [(b"host", b"external")], RAW_POST + [(b"origin", b"null")],
        RAW_POST + [(b"forwarded", b"for=127.0.0.1")],
        RAW_POST + [(b"x-forwarded-host", host[1])],
        RAW_POST + [(b"x-forwarded-proto", b"https")],
        RAW_POST + [(b"X-Forwarded-For", b"127.0.0.1")],
    ]
    invalid += [[(b"host", value), origin] for value in (
        b"localhost:8000", b"127.0.0.1", b"127.0.0.1:8001", b"127.0.0.2:8000",
        b"evil127.0.0.1:8000", b"127.0.0.1:8000.example", b"127.0.0.1:8000,external",
    )]
    invalid += [[host, (b"origin", value)] for value in (
        b"null", b"https://127.0.0.1:8000", b"http://127.0.0.1:8001", b"http://localhost:8000",
        b"http://user@127.0.0.1:8000", b"http://example.com", origin[1] + b"/",
        origin[1] + b",null", origin[1] + b"?suffix", origin[1] + b" ",
    )]
    for headers in invalid:
        # No receive events are supplied. Reading the body would fail the assertion.
        check(raw(app, headers=headers), 403, "REQUEST_REJECTED")
        if headers != [host]:
            check(raw(app, method="GET", path=ME, headers=headers), 403, "REQUEST_REJECTED")
    assert calls == []


def test_strict_login_transport_and_fields(client, app, db, monkeypatch):
    attempts = []
    monkeypatch.setattr(app.state.auth_service, "login", lambda *a, **k: attempts.append(True))
    for body in (
        b"\xff", b"{", b"", b"NaN", b'{"username":"a","username":"b","password":"x"}',
        b'{"username":"a","password":"b","pass\\u0077ord":"x"}', b"[" * 2000,
    ):
        check(raw(app, chunks=[(body, False)]), 400, "INVALID_REQUEST")
    for value in (
        None, [], {}, {"username": "Reader"}, {"password": PASSWORD},
        {**CREDENTIALS, "role": "reviewer"}, {**CREDENTIALS, "user_id": "r-1"},
        {**CREDENTIALS, "session_token": "fake"}, {**CREDENTIALS, "other": 0},
        {**CREDENTIALS, "password": 123}, {**CREDENTIALS, "password": None},
        {**CREDENTIALS, "username": True}, {**CREDENTIALS, "username": []},
        {**CREDENTIALS, "username": ""}, {**CREDENTIALS, "password": ""},
        {**CREDENTIALS, "username": "é" * 129}, {**CREDENTIALS, "password": "é" * 513},
        {**CREDENTIALS, "password": "\ud800"},
    ):
        response = raw(app, chunks=[(json.dumps(value).encode(), False)])
        check(response, 422, "INVALID_REQUEST")
        assert "synthetic" not in response.text
    for headers in (
        RAW_POST[:2], RAW_POST[:2] + [(b"content-type", b"text/plain")],
        RAW_POST + [RAW_POST[-1]], RAW_POST + [(b"content-encoding", b"gzip")],
        RAW_POST + [(b"content-length", b"-1")],
        RAW_POST + [(b"content-length", b"1")] * 2,
        RAW_POST + [(b"content-length", b"1"), (b"transfer-encoding", b"chunked")],
    ):
        check(raw(app, headers=headers), 400, "INVALID_REQUEST")
    check(raw(app, headers=RAW_POST + [(b"content-length", b"2")], chunks=[(b"x", False)]),
          400, "INVALID_REQUEST")
    assert not attempts and db.execute("SELECT count(*) FROM sessions").fetchone() == (0,)


def test_byte_limits_valid_unicode_and_chunked_transport(client, app, db):
    name, password = "é" * 128, "é" * 512
    db.execute("UPDATE users SET username=?, password_hash=? WHERE id='r-1'",
               (name, auth.hash_password(password)))
    data = json.dumps({"username": name, "password": password}, ensure_ascii=False).encode()
    limit = 16 * 1024
    check(raw(app, headers=RAW_POST + [(b"content-length", b"16385")]), 413, "PAYLOAD_TOO_LARGE")
    for extra in ([], [(b"transfer-encoding", b"chunked")], [(b"content-length", b"1")]):
        check(raw(app, headers=RAW_POST + extra, chunks=[(b" " * limit, True), (b"x", True)]),
              413, "PAYLOAD_TOO_LARGE")
    padded = data.ljust(limit)
    result = raw(app, chunks=[(padded[:15], True), (padded[15:], False)])
    assert check(result, 200)["user"]["id"] == "r-1"


def test_startup_barrier_once_per_lifespan_and_shutdown(app, factory, settings, db, monkeypatch):
    prior = factory(settings).login("Reader", PASSWORD)
    calls = []
    invalidate = auth.AuthService.invalidate_all_sessions

    def observe(self):
        assert app.state.auth_service is None
        calls.append(self)
        return invalidate(self)

    monkeypatch.setattr(auth.AuthService, "invalidate_all_sessions", observe)
    for index in (1, 2):
        check(raw(app), 503, "STORAGE_ERROR")
        check(raw(app, method="GET", path=ME), 503, "STORAGE_ERROR")
        check(raw(app, path=LOGOUT), 503, "STORAGE_ERROR")
        assert db.execute("SELECT count(*) FROM sessions").fetchone() == (1,)
        with TestClient(app, base_url=ORIGIN) as browser:
            assert db.execute("SELECT count(*) FROM sessions").fetchone() == (0,)
            check(browser.get(ME, headers={"Cookie": f"{COOKIE}={prior.session_token}"}),
                  401, "AUTH_REQUIRED")
            check(browser.get(HEALTH), 503, "STORAGE_ERROR")
            check(login(browser), 200)
            check(browser.get(ME), 200)
            assert len(calls) == index and calls[-1] is app.state.auth_service
            prior = app.state.auth_service.login("Reader", PASSWORD, previous_token=browser.cookies[COOKIE])
        assert app.state.auth_service is None


def test_startup_failure_is_sanitized_and_unavailable(app, db, settings):
    db.execute("DROP TABLE sessions")

    def broken(config):
        raise RuntimeError("sensitive SQL path")

    for candidate in (app, main.create_app(settings=settings, auth_factory=broken),
                      main.create_app(settings=settings, auth_factory=lambda config: None)):
        with pytest.raises(RuntimeError, match=r"^Authentication startup failed\.$"):
            with TestClient(candidate, base_url=ORIGIN):
                pytest.fail("Startup should have failed")
        assert candidate.state.auth_service is None
        check(raw(candidate), 503, "STORAGE_ERROR")


def test_diagnostic_default_never_opens_storage_or_exposes_workspace(monkeypatch, settings):
    calls = []

    def forbidden(*args, **kwargs):
        calls.append(True)
        raise AssertionError

    monkeypatch.setattr(sqlite3, "connect", forbidden)
    for candidate in (main.app, main.create_app(settings=settings)):
        with TestClient(candidate, base_url=ORIGIN) as browser:
            for path in (HEALTH, ME):
                check(browser.get(path), 503, "STORAGE_ERROR")
            check(login(browser), 503, "STORAGE_ERROR")
            check(logout(browser, "invalid"), 503, "STORAGE_ERROR")
    assert not calls and not settings.db_path.exists()


def test_routes_no_redirects_docs_or_resource_access(client):
    assert {(r.path, tuple(r.methods)) for r in router.routes} == {
        (LOGIN, ("POST",)), (ME, ("GET",)), (LOGOUT, ("POST",)), (HEALTH, ("GET",))
    }
    check(login(client, "Reviewer"), 200)
    for path in (ME + "/", "/docs", "/openapi.json", "/redoc", "/api/v1/missing",
                 "/api/v1/packs", "/api/v1/audit", "/api/v1/packs/a/documents"):
        check(client.get(path, follow_redirects=False), 404, "NOT_FOUND")
    for path in (LOGIN + "/", "/api/v1/search", "/api/v1/ask", "/api/v1/packs/import"):
        check(client.post(path, headers={"Origin": ORIGIN}, follow_redirects=False), 404, "NOT_FOUND")
    response = client.get(LOGIN)
    check(response, 405, "INVALID_REQUEST")
    assert response.headers["Allow"] == "POST"
    check(client.post(ME, headers={"Origin": ORIGIN}), 405, "INVALID_REQUEST")


def test_request_ids_error_redaction_and_threadpool(client, app, monkeypatch, caplog):
    service = app.state.auth_service
    caplog.set_level("DEBUG")
    responses = []
    supplied = "client-controlled"
    headers = {"Origin": ORIGIN, "X-Request-ID": supplied}
    response = client.post(LOGIN, json=CREDENTIALS, headers=headers)
    info = check(response, 200)
    raw_token = client.cookies[COOKIE]
    responses.append(response)
    responses.append(client.get(ME, headers={"Origin": "null", "X-Request-ID": supplied}))
    check(responses[-1], 403, "REQUEST_REJECTED")
    calls = []

    def broken(*args):
        with pytest.raises(RuntimeError):
            asyncio.get_running_loop()
        calls.append(threading.get_ident())
        raise RuntimeError("sensitive internal SQL path " + PASSWORD + raw_token + info["csrf_token"])

    monkeypatch.setattr(service, "resolve", broken)
    responses.append(client.get(ME, headers=headers))
    check(responses[-1], 500, "INTERNAL_ERROR")
    assert calls
    for secret in ("sensitive internal", PASSWORD, raw_token, info["csrf_token"]):
        assert secret not in caplog.text + responses[-1].text
    ids = {r.headers["X-Request-ID"] for r in responses}
    assert supplied not in ids and len(ids) == len(responses)


def test_framework_errors_are_sanitized(app):
    # Routes only on this isolated test instance, never on the production router.
    @app.get("/validation")
    def probe(value: int):
        raise HTTPException(500, detail="private details")

    with TestClient(app, base_url=ORIGIN) as browser:
        invalid = browser.get("/validation?value=hidden-input")
        check(invalid, 422, "INVALID_REQUEST")
        assert "hidden-input" not in invalid.text
        error = browser.get("/validation?value=1")
        check(error, 500, "INTERNAL_ERROR")
        assert "private details" not in error.text


def test_interrupted_response_cannot_send_second_envelope_or_leak_diagnostics():
    starts = []

    async def interrupt(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        raise RuntimeError("private transport details")

    async def send(message):
        starts.append(message)

    scope = {"type": "http", "method": "GET", "headers": RAW_POST}
    with pytest.raises(RuntimeError, match=r"^Response interrupted\.$") as caught:
        asyncio.run(SecurityBoundary(interrupt)(scope, None, send))
    assert caught.value.__suppress_context__ and len(starts) == 1
    headers = dict(starts[0]["headers"])
    assert headers[b"cache-control"] == b"no-store" and headers[b"x-request-id"]

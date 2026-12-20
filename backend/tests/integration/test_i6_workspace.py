"""I6 end-to-end: real HTTP, real SQLite, real signed packs and the real Cedar CLI.

Model inference is disabled (no operator flag), so Ask runs source-only.
"""

import os
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app import main
from backend.app.config import REPO_ROOT, Settings
from backend.app.services import cedar as cedar_module
from scripts.init_demo import upsert_demo_users, write_trust_registry
from scripts.make_fixtures import generate_demo_fixtures

HOST = "http://127.0.0.1:8000"
ORIGIN = {"Origin": HOST}
CANARY = "KAVACHFROSTCANARY42"
PW = {"demo-reader": "reader-pass-1", "demo-reviewer": "reviewer-pass-1"}


def _cedar_bin() -> str:
    for c in (
        os.environ.get("KAVACH_CEDAR_BIN"),
        str(REPO_ROOT / "tools" / "cedar" / "cedar"),
        str(REPO_ROOT / "tools" / "cedar" / "cedar.exe"),
        shutil.which("cedar"),
    ):
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    pytest.fail("Real Cedar CLI not found: run scripts/install_cedar.py or set KAVACH_CEDAR_BIN.")


@pytest.fixture(scope="module")
def signed(tmp_path_factory):
    root = tmp_path_factory.mktemp("publisher")
    key = root / "keys" / "demo.ed25519"
    out = root / "signed"
    generate_demo_fixtures(key_path=key, out_dir=out)
    from scripts.init_demo import ensure_publisher_keypair

    _, pub = ensure_publisher_keypair(key)
    return out, pub


@pytest.fixture
def settings(tmp_path, signed):
    _, pub = signed
    s = Settings(
        _env_file=None,
        KAVACH_DB=tmp_path / "kavach.sqlite3",
        KAVACH_TRUST_REGISTRY=tmp_path / "trusted_publishers.json",
        KAVACH_CEDAR_BIN=_cedar_bin(),
    )
    from backend.app.db import init_db

    init_db(s.db_path, invalidate_sessions=True)
    write_trust_registry(s.trust_registry_path, pub, replace=True)
    upsert_demo_users(s.db_path, reader_password=PW["demo-reader"],
                      reviewer_password=PW["demo-reviewer"], replace_existing=True)
    return s


@pytest.fixture
def app(settings):
    with TestClient(main.create_production_app(settings), base_url=HOST) as client:
        yield client


def login(client, username):
    r = client.post("/api/v1/auth/login", json={"username": username, "password": PW[username]}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    return {**ORIGIN, "X-CSRF-Token": r.json()["data"]["csrf_token"]}


def upload(client, headers, path: Path):
    return client.post("/api/v1/packs/import", headers=headers,
                       files={"file": (path.name, path.read_bytes(), "application/octet-stream")})


def rows(settings, sql):
    with closing(sqlite3.connect(settings.db_path)) as c:
        return c.execute(sql).fetchall()


def test_health_reports_real_readiness(app):
    r = app.get("/api/v1/health")
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["db"] is True and data["cedar_ready"] is True and data["ai_ready"] is False


def test_unknown_api_path_is_json_404(app):
    r = app.get("/api/v1/nope")
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"


def test_no_session_is_rejected_before_cedar(app, monkeypatch):
    calls = []
    real = cedar_module.CedarAuthorizer.authorize
    monkeypatch.setattr(cedar_module.CedarAuthorizer, "authorize",
                        lambda self, *a: calls.append(a) or real(self, *a))
    for method, path in (("get", "/api/v1/packs"), ("get", "/api/v1/audit")):
        assert getattr(app, method)(path).status_code == 401
    assert app.post("/api/v1/search", json={"query": "x"}, headers=ORIGIN).status_code == 401
    assert calls == []


def test_golden_workflow(app, settings, signed):
    out, _ = signed
    rev = login(app, "demo-reviewer")

    r = upload(app, rev, out / "winter-public-v1.kavach")
    assert r.status_code == 201, r.text
    body = r.json()["data"]
    assert body["reason"] == "ACCEPTED" and set(body["checks"].values()) == {"passed"}
    v1_id = body["pack"]["id"]

    r = upload(app, rev, out / "winter-public-v2.kavach")
    assert r.status_code == 201 and r.json()["data"]["pack"]["version"] == 2
    v2_id = r.json()["data"]["pack"]["id"]
    assert upload(app, rev, out / "reviewer-training-v1.kavach").status_code == 201

    # Tampered v3 rejected with checks; v2 stays current.
    r = upload(app, rev, out / "tampered-v3.kavach")
    assert r.status_code == 422 and r.json()["error"]["code"] == "BAD_SIGNATURE"
    assert r.json()["error"]["checks"]["signature"] == "failed"
    assert r.json()["error"]["checks"]["activation"] == "not_evaluated"
    # Replay of v1 is a rollback; same v2 bytes are idempotent.
    assert upload(app, rev, out / "winter-public-v1.kavach").json()["error"]["code"] == "VERSION_ROLLBACK"
    r = upload(app, rev, out / "winter-public-v2.kavach")
    assert r.status_code == 200 and r.json()["data"]["reason"] == "ALREADY_INSTALLED"
    for name, code in (("bad-hash.kavach", "HASH_MISMATCH"), ("unknown-key.kavach", "UNKNOWN_KEY"),
                       ("expired.kavach", "EXPIRED"), ("future-issued.kavach", "FUTURE_ISSUE"),
                       ("wrong-scope.kavach", "KEY_SCOPE_MISMATCH"), ("conflict-v2.kavach", "VERSION_CONFLICT")):
        assert upload(app, rev, out / name).json()["error"]["code"] == code, name

    packs = app.get("/api/v1/packs").json()["data"]["packs"]
    assert {(p["title"], p["version"], p["access"]) for p in packs} >= {(packs[0]["title"], 2, "public")}
    assert len(packs) == 2 and {p["access"] for p in packs} == {"public", "reviewer"}
    assert app.get(f"/api/v1/packs/{v1_id}/documents").status_code == 404  # superseded
    docs = app.get(f"/api/v1/packs/{v2_id}/documents").json()["data"]
    assert docs["version"] == 2 and docs["documents"]

    hits = app.post("/api/v1/search", json={"query": CANARY}, headers=rev).json()["data"]["hits"]
    assert len(hits) == 1 and CANARY in hits[0]["excerpt"]  # reviewer positive control

    r = app.post("/api/v1/ask", json={"question": "What should be in the winter kit?"}, headers=rev)
    assert r.status_code == 200, r.text
    ask = r.json()["data"]
    assert ask["mode"] == "sources" and ask["model"] is None and ask["answer"] == "" and ask["citations"]
    assert all(c["version"] == 2 or c["pack_id"] != v2_id for c in ask["citations"])

    audit = app.get("/api/v1/audit?limit=100").json()["data"]
    reasons = [e["reason_code"] for e in audit["events"]]
    assert "ACCEPTED" in reasons and "BAD_SIGNATURE" in reasons
    accepted = [e for e in audit["events"] if e["reason_code"] == "ACCEPTED"]
    assert all(e["policy_id"] == "workspace-reviewer" for e in accepted)

    # Reader: Cedar denies import before the body is read, filters packs and evidence.
    app.cookies.clear()
    rd = login(app, "demo-reader")
    before = rows(settings, "SELECT COUNT(*) FROM packs")
    r = upload(app, rd, out / "winter-public-v2.kavach")
    assert r.status_code == 403 and r.json()["error"] == {"code": "POLICY_DENIED", "message": "Access denied."}
    assert rows(settings, "SELECT COUNT(*) FROM packs") == before
    assert app.get("/api/v1/audit").status_code == 403
    reader_packs = app.get("/api/v1/packs").json()["data"]["packs"]
    assert [p["access"] for p in reader_packs] == ["public"]
    reviewer_pack = next(p["id"] for p in packs if p["access"] == "reviewer")
    nf_a = app.get(f"/api/v1/packs/{reviewer_pack}/documents")
    nf_b = app.get("/api/v1/packs/999999/documents")
    assert nf_a.status_code == nf_b.status_code == 404
    assert nf_a.json()["error"] == nf_b.json()["error"]
    r = app.post("/api/v1/search", json={"query": CANARY}, headers=rd)
    assert r.status_code == 200 and r.json()["data"]["hits"] == [] and CANARY not in r.text
    r = app.post("/api/v1/search", json={"query": "kit", "pack_id": reviewer_pack}, headers=rd)
    assert r.status_code == 404
    r = app.post("/api/v1/ask", json={"question": CANARY}, headers=rd)
    assert r.json()["data"] == {"mode": "no_evidence", "answer": "", "citations": [], "model": None,
                                "elapsed_ms": r.json()["data"]["elapsed_ms"]}
    denied = rows(settings, "SELECT action, outcome, reason_code, policy_id FROM audit_events "
                            "WHERE user_id='reader-01' AND outcome='denied'")
    assert ("ImportPack", "denied", "POLICY_DENIED", None) in denied


def test_reader_import_denied_before_multipart_parsing(app, monkeypatch):
    from backend.app import workspace

    def boom(*a, **k):
        raise AssertionError("multipart must not be parsed for a denied reader")

    monkeypatch.setattr(workspace, "_bounded_multipart", boom)
    rd = login(app, "demo-reader")
    r = app.post("/api/v1/packs/import", headers={**rd, "Content-Type": "multipart/form-data; boundary=x"},
                 content=b"not multipart at all")
    assert r.status_code == 403 and r.json()["error"]["code"] == "POLICY_DENIED"


def test_missing_csrf_and_bad_origin_rejected(app):
    login(app, "demo-reviewer")
    assert app.post("/api/v1/search", json={"query": "kit"}, headers=ORIGIN).status_code == 403
    assert app.post("/api/v1/search", json={"query": "kit"},
                    headers={"Origin": "http://evil.example"}).status_code == 403


@pytest.mark.parametrize("body", [
    {"query": ""}, {"query": " "}, {"query": "x" * 501}, {"query": "kit", "role": "reviewer"},
    {"query": "kit", "pack_id": True}, {"query": "kit", "pack_id": 0}, {"query": 5}, {},
])
def test_strict_search_body(app, body):
    rev = login(app, "demo-reviewer")
    assert app.post("/api/v1/search", json=body, headers=rev).status_code == 422


def test_oversized_upload_rejected(app):
    rev = login(app, "demo-reviewer")
    r = app.post("/api/v1/packs/import", headers=rev,
                 files={"file": ("big.kavach", b"x" * 1_200_000, "application/octet-stream")})
    assert r.status_code == 413 and r.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"


def test_malformed_and_extra_multipart_rejected(app, signed):
    out, _ = signed
    rev = login(app, "demo-reviewer")
    r = app.post("/api/v1/packs/import", headers=rev, files={"file": ("x", b"{not json", "text/plain")})
    assert r.status_code == 400 and r.json()["error"]["code"] == "MALFORMED_ENVELOPE"
    r = app.post("/api/v1/packs/import", headers=rev, data={"note": "x"},
                 files={"file": ("x", (out / "winter-public-v1.kavach").read_bytes(), "text/plain")})
    assert r.status_code == 400


def test_cedar_failure_fails_closed(app, signed, monkeypatch):
    out, _ = signed
    rev = login(app, "demo-reviewer")
    assert upload(app, rev, out / "winter-public-v1.kavach").status_code == 201

    def broken(self, *a):
        raise cedar_module.CedarError("engine timed out")

    monkeypatch.setattr(cedar_module.CedarAuthorizer, "authorize", broken)
    for r in (app.get("/api/v1/packs"),
              app.post("/api/v1/search", json={"query": "kit"}, headers=rev),
              app.post("/api/v1/ask", json={"question": "kit"}, headers=rev),
              upload(app, rev, out / "winter-public-v2.kavach")):
        assert r.status_code == 503 and r.json()["error"]["code"] == "CEDAR_ERROR"
        assert "data" not in r.json()


def test_stale_result_on_concurrent_supersession(app, settings, signed, monkeypatch):
    from backend.app import workspace

    out, _ = signed
    rev = login(app, "demo-reviewer")
    assert upload(app, rev, out / "winter-public-v1.kavach").status_code == 201
    real_release = workspace._release
    fired = []

    def import_v2_then_release(rt, request, scope, hits):
        if not fired:
            fired.append(1)
            from backend.app.services import trust
            from contextlib import closing as _c

            with _c(rt.connect()) as c:
                trust.verify_and_import_pack(
                    c, (out / "winter-public-v2.kavach").read_bytes(),
                    trust.load_trust_registry(settings.trust_registry_path),
                    user_id="reviewer-01", request_id="race", clock=rt.clock,
                )
        return real_release(rt, request, scope, hits)

    monkeypatch.setattr(workspace, "_release", import_v2_then_release)
    r = app.post("/api/v1/search", json={"query": "winter"}, headers=rev)
    assert r.status_code == 409 and r.json()["error"]["code"] == "RESULT_STALE"
    assert "hits" not in r.text


def test_stale_result_when_eligible_set_grows(app, settings, signed, monkeypatch):
    # Original citations stay valid; only the global eligible set changes.
    from backend.app import workspace
    from backend.app.services import trust

    out, _ = signed
    rev = login(app, "demo-reviewer")
    assert upload(app, rev, out / "winter-public-v1.kavach").status_code == 201
    real_release = workspace._release
    fired = []

    def add_pack_then_release(rt, request, scope, hits):
        if not fired:
            fired.append(1)
            with closing(rt.connect()) as c:
                trust.verify_and_import_pack(
                    c, (out / "reviewer-training-v1.kavach").read_bytes(),
                    trust.load_trust_registry(settings.trust_registry_path),
                    user_id="reviewer-01", request_id="race", clock=rt.clock,
                )
        return real_release(rt, request, scope, hits)

    monkeypatch.setattr(workspace, "_release", add_pack_then_release)
    r = app.post("/api/v1/search", json={"query": "winter"}, headers=rev)
    assert r.status_code == 409 and r.json()["error"]["code"] == "RESULT_STALE"


def test_restart_requires_new_login_and_keeps_packs(settings, signed):
    out, _ = signed
    with TestClient(main.create_production_app(settings), base_url=HOST) as c1:
        rev = login(c1, "demo-reviewer")
        assert upload(c1, rev, out / "winter-public-v1.kavach").status_code == 201
        cookie = c1.cookies.get("kavach_session")
    with TestClient(main.create_production_app(settings), base_url=HOST) as c2:
        c2.cookies.set("kavach_session", cookie, path="/api/v1")
        assert c2.get("/api/v1/auth/me").status_code == 401
        c2.cookies.clear()
        login(c2, "demo-reviewer")
        assert [p["version"] for p in c2.get("/api/v1/packs").json()["data"]["packs"]] == [1]


def test_startup_fails_closed_without_registry(settings):
    settings.trust_registry_path.unlink()
    with pytest.raises(RuntimeError, match="startup failed"):
        with TestClient(main.create_production_app(settings), base_url=HOST):
            pass


def test_static_ui_served_same_origin(settings, tmp_path, monkeypatch):
    import backend.app.config as config_module

    fake_root = tmp_path / "repo"
    (fake_root / "frontend" / "dist" / "assets").mkdir(parents=True)
    (fake_root / "frontend" / "dist" / "index.html").write_text("<!doctype html><title>KAVACH</title>")
    (fake_root / "frontend" / "dist" / "assets" / "app.js").write_text("console.log(1)")
    monkeypatch.setattr(config_module, "REPO_ROOT", fake_root)
    with TestClient(main.create_production_app(settings), base_url=HOST) as c:
        assert "KAVACH" in c.get("/").text
        assert "javascript" in c.get("/assets/app.js").headers["content-type"]
        assert c.get("/api/v1/unknown").json()["error"]["code"] == "NOT_FOUND"


def test_explicit_pack_denials_are_audited_without_identifying_the_pack(app, settings, signed):
    out, _ = signed
    rev = login(app, "demo-reviewer")
    installed = upload(app, rev, out / "reviewer-training-v1.kavach")
    pack_id = installed.json()["data"]["pack"]["id"]
    app.cookies.clear()
    rd = login(app, "demo-reader")
    missing = app.get("/api/v1/packs/999999/documents")
    assert missing.status_code == 404
    responses = [
        ("ViewPack", app.get(f"/api/v1/packs/{pack_id}/documents")),
        ("QueryPack", app.post("/api/v1/search", headers=rd, json={"query": CANARY, "pack_id": pack_id})),
        ("QueryPack", app.post("/api/v1/ask", headers=rd, json={"question": CANARY, "pack_id": pack_id})),
    ]
    for action, response in responses:
        assert response.status_code == 404
        assert response.json()["error"] == missing.json()["error"]
        request_id = response.headers["X-Request-ID"]
        with closing(sqlite3.connect(settings.db_path)) as conn:
            events = conn.execute(
                "SELECT user_id, action, outcome, reason_code, policy_id, pack_ref, safe_detail "
                "FROM audit_events WHERE request_id = ?", (request_id,),
            ).fetchall()
        assert len(events) == 1
        assert events[0][:6] == ("reader-01", action, "denied", "POLICY_DENIED", None, None)
        assert CANARY not in events[0][6]

    # Global filtering and nonexistent IDs are not rejected Cedar requests.
    assert app.get("/api/v1/packs").json()["data"]["packs"] == []
    assert app.post("/api/v1/search", headers=rd, json={"query": CANARY}).json()["data"]["hits"] == []
    assert rows(settings, "SELECT COUNT(*) FROM audit_events WHERE outcome='denied'") == [(3,)]


def test_rejected_multipart_has_one_safe_import_event(app, settings):
    rev = login(app, "demo-reviewer")
    response = app.post("/api/v1/packs/import", headers=rev, files={"other": ("invalid", b"unused")})
    assert response.status_code == 400
    assert "checks" not in response.json()["error"]
    assert rows(settings, "SELECT action, outcome, reason_code, policy_id, request_id, pack_ref FROM audit_events") == [
        ("ImportPack", "rejected", "MALFORMED_ENVELOPE", "workspace-reviewer",
         response.headers["X-Request-ID"], None)
    ]
    assert rows(settings, "SELECT COUNT(*) FROM packs") == [(0,)]


def test_query_engine_failure_audited_after_snapshot(app, settings, signed):
    out, _ = signed
    rev = login(app, "demo-reviewer")
    assert upload(app, rev, out / "winter-public-v1.kavach").status_code == 201
    rt = app.app.state.runtime
    rt.authorizer = cedar_module.CedarAuthorizer(
        "missing-cedar-on-release", settings.policy_path, settings.schema_path
    )
    response = app.post("/api/v1/search", headers=rev, json={"query": "layers"})
    assert response.status_code == 503 and response.json()["error"]["code"] == "CEDAR_ERROR"
    assert rows(settings, "SELECT action, reason_code, policy_id, request_id FROM audit_events WHERE outcome='error'") == [
        ("QueryPack", "CEDAR_ERROR", None, response.headers["X-Request-ID"])
    ]


@pytest.mark.parametrize("actor", ["demo-reader", "demo-reviewer"])
def test_declared_multipart_overflow_stops_before_cedar(app, settings, actor, monkeypatch):
    headers = login(app, actor)
    calls = []
    engine = app.app.state.runtime.authorizer
    real = engine.authorize

    def observe(principal, action, resource):
        calls.append(action)
        return real(principal, action, resource)

    monkeypatch.setattr(engine, "authorize", observe)
    response = app.post("/api/v1/packs/import", headers=headers, files={"file": ("test", b"x" * 1_114_113)})
    assert response.status_code == 413 and response.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"
    assert calls == []
    assert rows(settings, "SELECT COUNT(*) FROM audit_events") == [(0,)]


@pytest.mark.parametrize("documents", [False, True], ids=["list", "documents"])
def test_library_rechecks_supersession_before_release(app, settings, signed, monkeypatch, documents):
    from backend.app.services import trust

    out, _ = signed
    headers = login(app, "demo-reviewer")
    installed = upload(app, headers, out / "winter-public-v1.kavach")
    v1_id = installed.json()["data"]["pack"]["id"]
    rt = app.app.state.runtime
    real = rt.authorizer.authorize
    updates = []

    def publish_after_view(principal, action, resource):
        decision = real(principal, action, resource)
        if action == cedar_module.Action.VIEW_PACK and not updates:
            with closing(rt.connect()) as conn:
                outcome = trust.verify_and_import_pack(
                    conn, (out / "winter-public-v2.kavach").read_bytes(),
                    trust.load_trust_registry(settings.trust_registry_path),
                    user_id="reviewer-01", request_id="update-during-view",
                    registry_path=settings.trust_registry_path, clock=rt.clock,
                )
            updates.append(outcome.pack.id)
        return decision

    monkeypatch.setattr(rt.authorizer, "authorize", publish_after_view)
    path = f"/api/v1/packs/{v1_id}/documents" if documents else "/api/v1/packs"
    response = app.get(path)
    assert len(updates) == 1 and updates[0] != v1_id
    if documents:
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "NOT_FOUND" and "data" not in response.json()
    else:
        assert response.status_code == 200
        assert [(p["id"], p["version"]) for p in response.json()["data"]["packs"]] == [(updates[0], 2)]

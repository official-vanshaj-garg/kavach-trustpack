"""T13–T19: TrustPack lifecycle, atomic SQLite transactions, FTS5, and retrieval integration."""

from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from backend.app.db import connect, init_db, read_snapshot, rebuild_fts_from_active, write_tx
from backend.app.services.retrieval import retrieve
from backend.app.services.trust import (
    TrustVerificationError,
    TrustedPublisherEntry,
    load_verified_current_packs,
    verify_and_import_pack,
)
from scripts.make_fixtures import build_signed_pack

NOW = datetime(2026, 12, 18, 12, 0, 0, tzinfo=timezone.utc)


def _setup(tmp_path):
    db_path = tmp_path / "kavach.sqlite3"
    init_db(db_path)
    priv = Ed25519PrivateKey.generate()
    pub_b64 = base64.b64encode(
        priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    ).decode("ascii")
    reg = {
        "k1": TrustedPublisherEntry(
            publisher_id="demo-publisher",
            key_id="k1",
            public_key_b64=pub_b64,
            allowed_collections=["winter-public"],
            allowed_access=["public", "reviewer"],
            enabled=True,
        )
    }
    return db_path, priv, reg


def _pack(priv, version: int, text: str, *, issued_at: str, expires_at: str) -> bytes:
    return build_signed_pack(
        {
            "collection_id": "winter-public",
            "version": version,
            "access": "public",
            "title": f"Winter v{version}",
            "documents": [
                {
                    "doc_id": "kit-01",
                    "title": "Fictional winter kit",
                    "source_name": "Fictional demo",
                    "source_url": None,
                    "source_section": "Kit",
                    "text": text,
                }
            ],
        },
        private_key=priv,
        key_id="k1",
        issued_at=issued_at,
        expires_at=expires_at,
    )


def test_t13_t14_time_skew_and_expiry_boundary(tmp_path):
    db_path, priv, reg = _setup(tmp_path)
    with connect(db_path) as conn:
        # Exactly +300s skew is allowed
        within_skew = _pack(
            priv, 1, "Within skew",
            issued_at="2026-12-18T12:05:00Z",
            expires_at="2027-01-01T00:00:00Z",
        )
        res = verify_and_import_pack(conn, within_skew, reg, user_id="reviewer-01", request_id="t1", now=NOW)
        assert res.status_code == 201

        # +301s skew is rejected
        beyond_skew = _pack(
            priv, 2, "Beyond skew",
            issued_at="2026-12-18T12:05:01Z",
            expires_at="2027-01-01T00:00:00Z",
        )
        with pytest.raises(TrustVerificationError) as exc_future:
            verify_and_import_pack(conn, beyond_skew, reg, user_id="reviewer-01", request_id="t2", now=NOW)
        assert exc_future.value.code == "FUTURE_ISSUE"

        # Expired at exact equality (now == expires_at)
        expired_eq = _pack(
            priv, 2, "Expired eq",
            issued_at="2026-12-18T11:00:00Z",
            expires_at="2026-12-18T12:00:00Z",
        )
        with pytest.raises(TrustVerificationError) as exc_exp:
            verify_and_import_pack(conn, expired_eq, reg, user_id="reviewer-01", request_id="t3", now=NOW)
        assert exc_exp.value.code == "EXPIRED"


def test_t15_t18_version_lifecycle_and_retrieval_integration(tmp_path):
    db_path, priv, reg = _setup(tmp_path)
    v1 = _pack(
        priv, 1, "Fictional demo checklist v1. Pack a torch.",
        issued_at="2026-12-18T11:00:00Z", expires_at="2027-01-01T00:00:00Z",
    )
    v2 = _pack(
        priv, 2, "Fictional demo checklist v2. Pack a torch and spare battery.",
        issued_at="2026-12-18T11:30:00Z", expires_at="2027-01-01T00:00:00Z",
    )
    v2_conflict = _pack(
        priv, 2, "Conflicting v2 bytes.",
        issued_at="2026-12-18T11:30:00Z", expires_at="2027-01-01T00:00:00Z",
    )

    with connect(db_path) as conn:
        assert verify_and_import_pack(conn, v1, reg, user_id="reviewer-01", request_id="r1", now=NOW).status_code == 201
        assert verify_and_import_pack(conn, v2, reg, user_id="reviewer-01", request_id="r2", now=NOW).status_code == 201

        # Replay v1 -> 409 VERSION_ROLLBACK
        with pytest.raises(TrustVerificationError) as exc_rb:
            verify_and_import_pack(conn, v1, reg, user_id="reviewer-01", request_id="r3", now=NOW)
        assert exc_rb.value.status_code == 409
        assert exc_rb.value.code == "VERSION_ROLLBACK"

        # Duplicate v2 -> 200 ALREADY_INSTALLED (idempotent)
        dup = verify_and_import_pack(conn, v2, reg, user_id="reviewer-01", request_id="r4", now=NOW)
        assert dup.status_code == 200
        assert dup.reason == "ALREADY_INSTALLED"
        assert dup.checks["activation"] == "not_evaluated"

        # Same version, different bytes -> 409 VERSION_CONFLICT
        with pytest.raises(TrustVerificationError) as exc_conf:
            verify_and_import_pack(conn, v2_conflict, reg, user_id="reviewer-01", request_id="r5", now=NOW)
        assert exc_conf.value.status_code == 409
        assert exc_conf.value.code == "VERSION_CONFLICT"

        # Only v2 is in FTS and retrieval returns v2 evidence
        with read_snapshot(conn):
            verified_packs = load_verified_current_packs(conn, reg, now=NOW)
            assert len(verified_packs) == 1
            assert verified_packs[0].version == 2
            assert verified_packs[0].valid is True
            assert len(verified_packs[0].payload_digest) == 64
            hits = retrieve(conn, "spare battery", verified_packs[0].documents)
            assert len(hits) == 1
            assert hits[0].version == 2
            assert "spare battery" in hits[0].excerpt

        # Read-time expiry and key disablement never downgrade to v1
        later = datetime(2027, 1, 2, 0, 0, 0, tzinfo=timezone.utc)
        expired_view = load_verified_current_packs(conn, reg, now=later)
        assert len(expired_view) == 1
        assert expired_view[0].valid is False
        assert expired_view[0].documents == []

        reg["k1"] = reg["k1"].model_copy(update={"enabled": False})
        disabled_view = load_verified_current_packs(conn, reg, now=NOW)
        assert disabled_view[0].valid is False
        assert disabled_view[0].documents == []


def test_t19_forced_db_failure_rolls_back_atomically(tmp_path, monkeypatch):
    db_path, priv, reg = _setup(tmp_path)
    v1 = _pack(
        priv, 1, "Original v1 text.",
        issued_at="2026-12-18T11:00:00Z", expires_at="2027-01-01T00:00:00Z",
    )
    v2 = _pack(
        priv, 2, "New v2 text.",
        issued_at="2026-12-18T11:30:00Z", expires_at="2027-01-01T00:00:00Z",
    )

    with connect(db_path) as conn:
        verify_and_import_pack(conn, v1, reg, user_id="reviewer-01", request_id="r1", now=NOW)

        def _boom(*args, **kwargs):
            raise RuntimeError("forced failure during chunking")

        monkeypatch.setattr("backend.app.services.trust.chunk_text", _boom)
        with pytest.raises(RuntimeError):
            verify_and_import_pack(conn, v2, reg, user_id="reviewer-01", request_id="r2", now=NOW)

        # Pointer, highest_version, and FTS remain on v1
        row = conn.execute(
            "SELECT highest_version FROM collections WHERE collection_id = 'winter-public';"
        ).fetchone()
        assert row[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM packs;").fetchone()[0] == 1
        with write_tx(conn):
            rebuilt = rebuild_fts_from_active(conn)
        assert rebuilt == 1


def test_i6_revalidation_boundary_and_policy_id_audit(tmp_path):
    db_path, priv, reg = _setup(tmp_path)
    v1 = _pack(
        priv, 1, "Original v1 text.",
        issued_at="2026-12-18T11:00:00Z", expires_at="2027-01-01T00:00:00Z",
    )
    v2 = _pack(
        priv, 2, "New v2 text.",
        issued_at="2026-12-18T11:30:00Z", expires_at="2027-01-01T00:00:00Z",
    )

    with connect(db_path) as conn:
        outcome = verify_and_import_pack(
            conn, v1, reg, user_id="reviewer-01", request_id="r1",
            policy_id=("workspace-reviewer",), now=NOW,
        )
        assert outcome.status_code == 201
        policy_row = conn.execute(
            "SELECT policy_id FROM audit_events ORDER BY id DESC LIMIT 1;"
        ).fetchone()
        assert policy_row[0] == "workspace-reviewer"

        def _deny_on_recheck() -> None:
            raise TrustVerificationError(403, "POLICY_DENIED", "Access denied.")

        with pytest.raises(TrustVerificationError) as exc:
            verify_and_import_pack(
                conn, v2, reg, user_id="reviewer-01", request_id="r2",
                policy_id=("workspace-reviewer",),
                revalidate_before_activate=_deny_on_recheck, now=NOW,
            )
        assert exc.value.code == "POLICY_DENIED"
        assert conn.execute("SELECT highest_version FROM collections;").fetchone()[0] == 1


def test_db_r01_r02_r03_r05_r07_r08_r09_hardening(tmp_path):
    import json
    import sqlite3
    from contextlib import closing
    from backend.app.db import delete_expired_sessions

    db_path, priv, reg = _setup(tmp_path)
    reg_path = tmp_path / "registry.json"
    reg_path.write_text(
        json.dumps([
            {
                "publisher_id": "demo-publisher",
                "key_id": "k1",
                "public_key_b64": reg["k1"].public_key_b64,
                "allowed_collections": ["winter-public"],
                "allowed_access": ["public", "reviewer"],
                "enabled": True,
            }
        ]),
        encoding="utf-8",
    )

    v1 = _pack(priv, 1, "Original v1 text.", issued_at="2026-12-18T11:00:00Z", expires_at="2027-01-01T00:00:00Z")
    v2 = _pack(priv, 2, "New v2 text.", issued_at="2026-12-18T11:30:00Z", expires_at="2027-01-01T00:00:00Z")

    with closing(connect(db_path)) as conn:
        # DB-R01: Deferred FK failure at COMMIT rolls back cleanly
        with write_tx(conn):
            conn.execute("PRAGMA defer_foreign_keys = ON;")
        with pytest.raises(sqlite3.IntegrityError):
            with write_tx(conn):
                conn.execute("PRAGMA defer_foreign_keys = ON;")
                conn.execute(
                    "INSERT INTO sessions(token_hash, user_id, expires_at, csrf_hash) VALUES ('t', 'missing-user', '2027-01-01T00:00:00Z', 'c');"
                )
        assert conn.in_transaction is False

        # DB-R08: Fractional-second expiry comparison preserves 12:00:00.500000Z at 12:00:00Z
        with write_tx(conn):
            conn.execute("INSERT INTO users(id, username, password_hash, role, enabled) VALUES ('u1', 'u1', 'h', 'reader', 1);")
            conn.execute("INSERT INTO sessions(token_hash, user_id, expires_at, csrf_hash) VALUES ('t1', 'u1', '2026-12-18T12:00:00.500000Z', 'c1');")
            deleted = delete_expired_sessions(conn, "2026-12-18T12:00:00Z")
        assert deleted == 0

        # Import v1
        verify_and_import_pack(conn, v1, reg, user_id="reviewer-01", request_id="r1", now=NOW)

        # DB-R03: Key disabled on disk before activation blocks v2
        reg_disabled = json.loads(reg_path.read_text(encoding="utf-8"))
        reg_disabled[0]["enabled"] = False
        reg_path.write_text(json.dumps(reg_disabled), encoding="utf-8")
        with pytest.raises(TrustVerificationError) as exc_dis:
            verify_and_import_pack(conn, v2, reg, user_id="reviewer-01", request_id="r-dis", registry_path=reg_path, now=NOW)
        assert exc_dis.value.code == "KEY_DISABLED"

        # DB-R03: Public-key rotation under the same key_id rejects stale signature
        rotated_priv = Ed25519PrivateKey.generate()
        rotated_pub_b64 = base64.b64encode(
            rotated_priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        ).decode("ascii")
        reg_rotated = json.loads(reg_path.read_text(encoding="utf-8"))
        reg_rotated[0]["enabled"] = True
        reg_rotated[0]["public_key_b64"] = rotated_pub_b64
        reg_path.write_text(json.dumps(reg_rotated), encoding="utf-8")
        with pytest.raises(TrustVerificationError) as exc_rot:
            verify_and_import_pack(conn, v2, reg, user_id="reviewer-01", request_id="r-rot", registry_path=reg_path, now=NOW)
        assert exc_rot.value.code == "BAD_SIGNATURE"
        assert conn.execute("SELECT highest_version FROM collections;").fetchone()[0] == 1

        reg_disabled[0]["enabled"] = True
        reg_disabled[0]["public_key_b64"] = reg["k1"].public_key_b64
        reg_path.write_text(json.dumps(reg_disabled), encoding="utf-8")

        # DB-R09: Tampered cached pack metadata, altered document title, or corrupt envelope fails duplicate import
        with write_tx(conn):
            conn.execute("UPDATE packs SET title = 'tampered' WHERE version = 1;")
        with pytest.raises(TrustVerificationError) as exc_dup:
            verify_and_import_pack(conn, v1, reg, user_id="reviewer-01", request_id="r-dup", now=NOW)
        assert exc_dup.value.code == "STORAGE_ERROR"
        with write_tx(conn):
            conn.execute("UPDATE packs SET title = 'Winter v1' WHERE version = 1;")

        with write_tx(conn):
            conn.execute("UPDATE documents SET title = 'Altered doc title' WHERE pack_id = 1;")
        with pytest.raises(TrustVerificationError) as exc_dup_doc:
            verify_and_import_pack(conn, v1, reg, user_id="reviewer-01", request_id="r-dup-doc", now=NOW)
        assert exc_dup_doc.value.code == "STORAGE_ERROR"
        with write_tx(conn):
            conn.execute("UPDATE documents SET title = 'Fictional winter kit' WHERE pack_id = 1;")

        orig_env = conn.execute("SELECT envelope FROM packs WHERE version = 1;").fetchone()[0]
        with write_tx(conn):
            conn.execute("UPDATE packs SET envelope = ? WHERE version = 1;", (sqlite3.Binary(b"{}"),))
        with pytest.raises(TrustVerificationError) as exc_dup_env:
            verify_and_import_pack(conn, v1, reg, user_id="reviewer-01", request_id="r-dup-env", now=NOW)
        assert exc_dup_env.value.code == "STORAGE_ERROR"
        with write_tx(conn):
            conn.execute("UPDATE packs SET envelope = ? WHERE version = 1;", (sqlite3.Binary(orig_env),))

        # DB-R05: Altered chunk text OR altered document title is excluded from rebuild_fts_from_active
        with write_tx(conn):
            conn.execute("UPDATE chunks SET text = 'Altered';")
            rebuilt = rebuild_fts_from_active(conn, registry=reg, now=NOW)
        assert rebuilt == 0
        with write_tx(conn):
            conn.execute("UPDATE chunks SET text = 'Original v1 text.';")
            conn.execute("UPDATE documents SET title = 'Altered doc title' WHERE pack_id = 1;")
            rebuilt_doc_title = rebuild_fts_from_active(conn, registry=reg, now=NOW)
        assert rebuilt_doc_title == 0
        with write_tx(conn):
            conn.execute("UPDATE documents SET title = 'Fictional winter kit' WHERE pack_id = 1;")
            rebuilt_ok = rebuild_fts_from_active(conn, registry=reg, now=NOW)
        assert rebuilt_ok == 1

        # DB-R01: BaseException inside write_tx rolls back cleanly
        with pytest.raises(KeyboardInterrupt):
            with write_tx(conn):
                conn.execute(
                    "INSERT INTO audit_events(occurred_at, user_id, action, outcome, reason_code, pack_ref, policy_id, request_id, safe_detail) "
                    "VALUES ('2026-12-18T12:00:00Z', 'u1', 'Test', 'ok', 'OK', NULL, NULL, 'r-int', 'd');"
                )
                raise KeyboardInterrupt
        assert conn.in_transaction is False

        # DB-R07: Silent trigger suppressing audit insert fails closed on ALREADY_INSTALLED and ACCEPTED
        with write_tx(conn):
            conn.execute(
                """
                CREATE TRIGGER suppress_audit BEFORE INSERT ON audit_events
                WHEN NEW.reason_code IN ('ACCEPTED', 'ALREADY_INSTALLED')
                BEGIN
                    SELECT RAISE(IGNORE);
                END;
                """
            )
        with pytest.raises(TrustVerificationError) as exc_aud_dup:
            verify_and_import_pack(conn, v1, reg, user_id="reviewer-01", request_id="r-sup-dup", now=NOW)
        assert exc_aud_dup.value.code == "STORAGE_ERROR"
        with pytest.raises(TrustVerificationError) as exc_aud_acc:
            verify_and_import_pack(conn, v2, reg, user_id="reviewer-01", request_id="r-sup-acc", now=NOW)
        assert exc_aud_acc.value.code == "STORAGE_ERROR"
        assert conn.execute("SELECT highest_version FROM collections;").fetchone()[0] == 1
        with write_tx(conn):
            conn.execute("DROP TRIGGER suppress_audit;")

        # DB-R02: Retained higher version without collection pointer blocks import
        with write_tx(conn):
            conn.execute("DELETE FROM collections;")
        with pytest.raises(TrustVerificationError) as exc_hist:
            verify_and_import_pack(conn, v2, reg, user_id="reviewer-01", request_id="r-hist", now=NOW)
        assert exc_hist.value.code == "STORAGE_ERROR"

    # DB-R08: init_db closes file handle (can rename immediately) & rejects incompatible/legacy nullable schema
    renamed = tmp_path / "renamed.sqlite3"
    db_path.rename(renamed)
    bad_db = tmp_path / "bad.sqlite3"
    with closing(sqlite3.connect(bad_db)) as bconn:
        bconn.execute("CREATE TABLE users(id TEXT PRIMARY KEY);")
    with pytest.raises(sqlite3.DatabaseError):
        init_db(bad_db)

    legacy_nullable = tmp_path / "legacy_nullable.sqlite3"
    with closing(sqlite3.connect(legacy_nullable)) as lconn:
        lconn.executescript(
            """
            CREATE TABLE users(id TEXT PRIMARY KEY, username TEXT UNIQUE, password_hash TEXT, role TEXT, enabled INTEGER);
            CREATE TABLE sessions(token_hash TEXT PRIMARY KEY, user_id TEXT REFERENCES users(id), expires_at TEXT, csrf_hash TEXT);
            CREATE TABLE packs(id INTEGER PRIMARY KEY, publisher_id TEXT, collection_id TEXT, version INTEGER, key_id TEXT, title TEXT, access TEXT, issued_at TEXT, expires_at TEXT, payload_digest TEXT, envelope BLOB, imported_at TEXT, UNIQUE(publisher_id, collection_id, version));
            CREATE TABLE collections(publisher_id TEXT, collection_id TEXT, current_pack_id INTEGER REFERENCES packs(id), highest_version INTEGER, PRIMARY KEY(publisher_id, collection_id));
            CREATE TABLE documents(id INTEGER PRIMARY KEY, pack_id INTEGER REFERENCES packs(id), doc_id TEXT, title TEXT, source_name TEXT, source_url TEXT, source_section TEXT, text TEXT, sha256 TEXT, UNIQUE(pack_id, doc_id));
            CREATE TABLE chunks(id INTEGER PRIMARY KEY, document_id INTEGER REFERENCES documents(id), chunk_no INTEGER, text TEXT, start_offset INTEGER, end_offset INTEGER, UNIQUE(document_id, chunk_no));
            CREATE VIRTUAL TABLE chunks_fts USING fts5(chunk_id UNINDEXED, title, text);
            CREATE TABLE audit_events(id INTEGER PRIMARY KEY, occurred_at TEXT, user_id TEXT, action TEXT, outcome TEXT, reason_code TEXT, pack_ref TEXT, policy_id TEXT, request_id TEXT, safe_detail TEXT);
            """
        )
    with pytest.raises(sqlite3.DatabaseError):
        init_db(legacy_nullable)


def test_db_r02_two_collection_fts_isolation(tmp_path):
    from contextlib import closing

    db_path = tmp_path / "two_col.sqlite3"
    init_db(db_path)
    priv = Ed25519PrivateKey.generate()
    pub_b64 = base64.b64encode(
        priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    ).decode("ascii")
    reg = {
        "k1": TrustedPublisherEntry(
            publisher_id="demo-publisher",
            key_id="k1",
            public_key_b64=pub_b64,
            allowed_collections=["col-a", "col-b"],
            allowed_access=["public", "reviewer"],
            enabled=True,
        )
    }
    a1 = build_signed_pack(
        {"collection_id": "col-a", "version": 1, "access": "public", "title": "A1", "documents": [{"doc_id": "a", "title": "Doc A1", "source_name": "Demo", "source_url": None, "source_section": "S", "text": "Alpha one text."}]},
        private_key=priv, key_id="k1", issued_at="2026-12-18T11:00:00Z", expires_at="2027-01-01T00:00:00Z",
    )
    a2 = build_signed_pack(
        {"collection_id": "col-a", "version": 2, "access": "public", "title": "A2", "documents": [{"doc_id": "a", "title": "Doc A2", "source_name": "Demo", "source_url": None, "source_section": "S", "text": "Alpha two text."}]},
        private_key=priv, key_id="k1", issued_at="2026-12-18T11:30:00Z", expires_at="2027-01-01T00:00:00Z",
    )
    b1 = build_signed_pack(
        {"collection_id": "col-b", "version": 1, "access": "reviewer", "title": "B1", "documents": [{"doc_id": "b", "title": "Doc B1", "source_name": "Demo", "source_url": None, "source_section": "S", "text": "Bravo canary text."}]},
        private_key=priv, key_id="k1", issued_at="2026-12-18T11:00:00Z", expires_at="2027-01-01T00:00:00Z",
    )
    with closing(connect(db_path)) as conn:
        verify_and_import_pack(conn, a1, reg, user_id="reviewer-01", request_id="r1", now=NOW)
        verify_and_import_pack(conn, b1, reg, user_id="reviewer-01", request_id="r2", now=NOW)
        verify_and_import_pack(conn, a2, reg, user_id="reviewer-01", request_id="r3", now=NOW)
        fts_titles = {row[0] for row in conn.execute("SELECT title FROM chunks_fts;").fetchall()}
        assert fts_titles == {"Doc A2", "Doc B1"}


def test_db_r04_init_demo_preserves_existing_state(tmp_path):
    from contextlib import closing
    from scripts.init_demo import upsert_demo_users, write_trust_registry

    db_path = tmp_path / "demo.sqlite3"
    reg_path = tmp_path / "reg.json"
    init_db(db_path, invalidate_sessions=False)
    upsert_demo_users(db_path, reader_password="pw1", reviewer_password="pw2")
    write_trust_registry(reg_path, "A" * 44)

    # Disable demo-reader and add custom publisher + session
    import json
    entries = json.loads(reg_path.read_text(encoding="utf-8"))
    entries[0]["enabled"] = False
    entries.append({"publisher_id": "other", "key_id": "k2", "public_key_b64": "B" * 44, "allowed_collections": ["c"], "allowed_access": ["public"], "enabled": True})
    reg_path.write_text(json.dumps(entries), encoding="utf-8")
    with closing(connect(db_path)) as conn:
        with write_tx(conn):
            conn.execute("UPDATE users SET enabled = 0 WHERE id = 'reader-01';")
            conn.execute("INSERT INTO sessions(token_hash, user_id, expires_at, csrf_hash) VALUES ('s1', 'reviewer-01', '2027-01-01T00:00:00Z', 'c1');")

    # Ordinary re-init with matching local key preserves disabled flags, additional publisher, and active session
    init_db(db_path, invalidate_sessions=False)
    write_trust_registry(reg_path, "A" * 44, replace=False)
    upsert_demo_users(db_path, reader_password="new", reviewer_password="new", replace_existing=False)

    after_entries = json.loads(reg_path.read_text(encoding="utf-8"))
    assert len(after_entries) == 2
    assert after_entries[0]["enabled"] is False
    with closing(connect(db_path)) as conn:
        assert conn.execute("SELECT enabled FROM users WHERE id = 'reader-01';").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM sessions;").fetchone()[0] == 1

    # DB-R04: Mismatched existing key for demo-publisher-key-1 halts without overwriting registry
    with pytest.raises(ValueError):
        write_trust_registry(reg_path, "D" * 44, replace=False)
    assert json.loads(reg_path.read_text(encoding="utf-8"))[0]["public_key_b64"] == "A" * 44

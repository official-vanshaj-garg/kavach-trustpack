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

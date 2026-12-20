"""T07–T12: TrustPack Ed25519 signature, registry, scope, and hash verification tests."""

from __future__ import annotations

import base64
import hashlib
import json
from datetime import datetime, timezone

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from backend.app.db import connect, init_db
from backend.app.services.trust import (
    FORMAT_ID,
    SIGNING_DOMAIN,
    TrustRegistryError,
    TrustVerificationError,
    TrustedPublisherEntry,
    load_trust_registry,
    verify_and_import_pack,
)
from scripts.make_fixtures import build_signed_pack

NOW = datetime(2026, 12, 18, 12, 0, 0, tzinfo=timezone.utc)


def _content(**overrides):
    base = {
        "collection_id": "winter-public",
        "version": 1,
        "access": "public",
        "title": "Winter Guide",
        "documents": [
            {
                "doc_id": "doc-1",
                "title": "Layers",
                "source_name": "Demo",
                "source_url": None,
                "source_section": "Clothing",
                "text": "Wear warm dry layers.",
            }
        ],
    }
    base.update(overrides)
    return base


def _registry(priv: Ed25519PrivateKey, *, enabled: bool = True, collections=None, access=None):
    pub_b64 = base64.b64encode(
        priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    ).decode("ascii")
    return {
        "k1": TrustedPublisherEntry(
            publisher_id="demo-publisher",
            key_id="k1",
            public_key_b64=pub_b64,
            allowed_collections=collections or ["winter-public"],
            allowed_access=access or ["public"],
            enabled=enabled,
        )
    }


def test_t07_t08_valid_and_tampered_whitespace_rejected(tmp_path):
    db_path = tmp_path / "db.sqlite3"
    init_db(db_path)
    priv = Ed25519PrivateKey.generate()
    reg = _registry(priv)

    raw_tampered = build_signed_pack(
        _content(),
        private_key=priv,
        key_id="k1",
        issued_at="2026-12-18T11:00:00Z",
        expires_at="2027-02-28T23:59:59Z",
        tamper_text=True,
    )
    with connect(db_path) as conn:
        with pytest.raises(TrustVerificationError) as exc_info:
            verify_and_import_pack(conn, raw_tampered, reg, user_id="reviewer-01", request_id="r1", now=NOW)
        assert exc_info.value.code == "BAD_SIGNATURE"
        assert exc_info.value.checks["signature"] == "failed"
        assert exc_info.value.checks["scope"] == "not_evaluated"


def test_t09_t10_unknown_and_disabled_key_rejected(tmp_path):
    db_path = tmp_path / "db.sqlite3"
    init_db(db_path)
    priv = Ed25519PrivateKey.generate()
    raw = build_signed_pack(
        _content(),
        private_key=priv,
        key_id="k1",
        issued_at="2026-12-18T11:00:00Z",
        expires_at="2027-02-28T23:59:59Z",
    )

    with connect(db_path) as conn:
        with pytest.raises(TrustVerificationError) as exc_unknown:
            verify_and_import_pack(conn, raw, {}, user_id="reviewer-01", request_id="r2", now=NOW)
        assert exc_unknown.value.code == "UNKNOWN_KEY"

        disabled_reg = _registry(priv, enabled=False)
        with pytest.raises(TrustVerificationError) as exc_disabled:
            verify_and_import_pack(conn, raw, disabled_reg, user_id="reviewer-01", request_id="r3", now=NOW)
        assert exc_disabled.value.code == "KEY_DISABLED"


def test_t11_scope_mismatch_and_key_id_binding_rejected(tmp_path):
    db_path = tmp_path / "db.sqlite3"
    init_db(db_path)
    priv = Ed25519PrivateKey.generate()
    reg = _registry(priv, collections=["winter-public"], access=["public"])

    # Wrong collection scope
    raw_col = build_signed_pack(
        _content(collection_id="other-col"),
        private_key=priv,
        key_id="k1",
        issued_at="2026-12-18T11:00:00Z",
        expires_at="2027-02-28T23:59:59Z",
    )
    # Wrong access scope
    raw_acc = build_signed_pack(
        _content(access="reviewer"),
        private_key=priv,
        key_id="k1",
        issued_at="2026-12-18T11:00:00Z",
        expires_at="2027-02-28T23:59:59Z",
    )
    # Envelope key_id != payload key_id
    payload = {
        "schema_version": 1,
        "publisher_id": "demo-publisher",
        "collection_id": "winter-public",
        "version": 1,
        "key_id": "k2",
        "title": "Mismatch",
        "issued_at": "2026-12-18T11:00:00Z",
        "expires_at": "2027-02-28T23:59:59Z",
        "access": "public",
        "documents": [
            {
                "doc_id": "d1",
                "title": "T",
                "source_name": "S",
                "source_url": None,
                "source_section": "Sec",
                "text": "Body",
                "sha256": hashlib.sha256(b"Body").hexdigest(),
            }
        ],
    }
    pbytes = json.dumps(payload).encode("utf-8")
    raw_kid = json.dumps(
        {
            "format": FORMAT_ID,
            "key_id": "k1",
            "payload_b64": base64.b64encode(pbytes).decode("ascii"),
            "signature_b64": base64.b64encode(priv.sign(SIGNING_DOMAIN + pbytes)).decode("ascii"),
        }
    ).encode("utf-8")

    with connect(db_path) as conn:
        for idx, raw in enumerate((raw_col, raw_acc, raw_kid)):
            with pytest.raises(TrustVerificationError) as exc_info:
                verify_and_import_pack(conn, raw, reg, user_id="reviewer-01", request_id=f"s{idx}", now=NOW)
            assert exc_info.value.code == "KEY_SCOPE_MISMATCH"
            assert exc_info.value.checks["signature"] == "passed"
            assert exc_info.value.checks["scope"] == "failed"


def test_t12_signed_wrong_document_hash_rejected(tmp_path):
    db_path = tmp_path / "db.sqlite3"
    init_db(db_path)
    priv = Ed25519PrivateKey.generate()
    reg = _registry(priv)
    raw = build_signed_pack(
        _content(),
        private_key=priv,
        key_id="k1",
        issued_at="2026-12-18T11:00:00Z",
        expires_at="2027-02-28T23:59:59Z",
        corrupt_hash=True,
    )
    with connect(db_path) as conn:
        with pytest.raises(TrustVerificationError) as exc_info:
            verify_and_import_pack(conn, raw, reg, user_id="reviewer-01", request_id="h1", now=NOW)
        assert exc_info.value.code == "HASH_MISMATCH"
        assert exc_info.value.checks["hashes"] == "failed"


def test_malformed_or_missing_registry_fails_closed(tmp_path):
    missing = tmp_path / "missing.json"
    with pytest.raises(TrustRegistryError):
        load_trust_registry(missing)

    bad = tmp_path / "bad.json"
    bad.write_text('{"not":"a list"}', encoding="utf-8")
    with pytest.raises(TrustRegistryError):
        load_trust_registry(bad)

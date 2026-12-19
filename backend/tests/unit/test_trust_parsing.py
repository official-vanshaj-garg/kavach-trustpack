"""T01–T06: Strict TrustPack v1 envelope and payload parsing tests."""

from __future__ import annotations

import base64
import hashlib
import json
from datetime import datetime, timezone

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from backend.app.db import init_db
from backend.app.services.trust import (
    FORMAT_ID,
    MAX_PAYLOAD_BYTES,
    MAX_UPLOAD_BYTES,
    SIGNING_DOMAIN,
    TrustVerificationError,
    TrustedPublisherEntry,
    verify_and_import_pack,
)

NOW = datetime(2026, 12, 18, 12, 0, 0, tzinfo=timezone.utc)


def _setup(tmp_path):
    db_path = tmp_path / "test.sqlite3"
    init_db(db_path)
    priv = Ed25519PrivateKey.generate()
    pub_b64 = base64.b64encode(
        priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    ).decode("ascii")
    registry = {
        "k1": TrustedPublisherEntry(
            publisher_id="pub1",
            key_id="k1",
            public_key_b64=pub_b64,
            allowed_collections=["col1"],
            allowed_access=["public", "reviewer"],
            enabled=True,
        )
    }
    return db_path, priv, registry


def _sign_raw_payload(priv: Ed25519PrivateKey, payload_bytes: bytes, key_id: str = "k1") -> bytes:
    sig = priv.sign(SIGNING_DOMAIN + payload_bytes)
    env = {
        "format": FORMAT_ID,
        "key_id": key_id,
        "payload_b64": base64.b64encode(payload_bytes).decode("ascii"),
        "signature_b64": base64.b64encode(sig).decode("ascii"),
    }
    return json.dumps(env).encode("utf-8")


def _valid_payload(**overrides) -> dict:
    text = overrides.pop("text", "Safe cold-wave preparedness text.")
    doc = {
        "doc_id": "doc-1",
        "title": "Cold wave",
        "source_name": "Demo",
        "source_url": None,
        "source_section": "Sec 1",
        "text": text,
        "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
    }
    doc.update(overrides.pop("doc_overrides", {}))
    base = {
        "schema_version": 1,
        "publisher_id": "pub1",
        "collection_id": "col1",
        "version": 1,
        "key_id": "k1",
        "title": "Winter Pack",
        "issued_at": "2026-12-18T11:00:00Z",
        "expires_at": "2027-02-28T23:59:59Z",
        "access": "public",
        "documents": [doc],
    }
    base.update(overrides)
    return base


def test_t01_valid_envelope_accepted(tmp_path):
    from backend.app.db import connect

    db_path, priv, reg = _setup(tmp_path)
    raw = _sign_raw_payload(priv, json.dumps(_valid_payload()).encode("utf-8"))
    with connect(db_path) as conn:
        outcome = verify_and_import_pack(conn, raw, reg, user_id="reviewer-01", request_id="r1", now=NOW)
    assert outcome.status_code == 201
    assert outcome.reason == "ACCEPTED"
    assert outcome.checks == {
        "signature": "passed",
        "scope": "passed",
        "hashes": "passed",
        "time": "passed",
        "version": "passed",
        "activation": "passed",
    }


@pytest.mark.parametrize(
    "raw_bytes",
    [
        b"\xff\xfe{not utf8}",
        b"{not json",
        b"[]",
        b'{"format":"kavach-trustpack/v1","format":"kavach-trustpack/v1","key_id":"k1","payload_b64":"e30=","signature_b64":"AAAA"}',
        b'{"format":"kavach-trustpack/v1","key_id":"k1","payload_b64":"e30=","signature_b64":"AAAA","extra":1}',
        b'{"format":"kavach-trustpack/v1","key_id":"k1","payload_b64":"not!b64","signature_b64":"AAAA"}',
        b'{"format":"kavach-trustpack/v1","key_id":"k1","payload_b64":"e30","signature_b64":"AAAA"}',
        b'{"format":"kavach-trustpack/v1","key_id":"k1","payload_b64":"e30=","signature_b64":"AAAA","x":NaN}',
    ],
)
def test_t02_t05_malformed_envelopes_rejected(tmp_path, raw_bytes):
    from backend.app.db import connect

    db_path, _priv, reg = _setup(tmp_path)
    with connect(db_path) as conn:
        with pytest.raises(TrustVerificationError) as exc_info:
            verify_and_import_pack(conn, raw_bytes, reg, user_id="reviewer-01", request_id="r2", now=NOW)
        assert exc_info.value.status_code == 400
        assert exc_info.value.code == "MALFORMED_ENVELOPE"
        assert conn.execute("SELECT COUNT(*) FROM packs;").fetchone()[0] == 0


def test_t06_oversized_upload_and_payload_rejected(tmp_path):
    from backend.app.db import connect

    db_path, priv, reg = _setup(tmp_path)
    with connect(db_path) as conn:
        with pytest.raises(TrustVerificationError) as exc_info:
            verify_and_import_pack(
                conn, b"{" + b" " * MAX_UPLOAD_BYTES, reg, user_id="reviewer-01", request_id="r3", now=NOW
            )
        assert exc_info.value.status_code == 413
        assert exc_info.value.code == "PAYLOAD_TOO_LARGE"

        big_payload = b" " * (MAX_PAYLOAD_BYTES + 1)
        raw = _sign_raw_payload(priv, big_payload)
        with pytest.raises(TrustVerificationError) as exc_info2:
            verify_and_import_pack(conn, raw, reg, user_id="reviewer-01", request_id="r4", now=NOW)
        assert exc_info2.value.status_code == 413
        assert exc_info2.value.code == "PAYLOAD_TOO_LARGE"


@pytest.mark.parametrize(
    "payload_raw",
    [
        b'{"schema_version":1,"schema_version":1}',
        json.dumps(_valid_payload(schema_version=True)).encode("utf-8"),
        json.dumps(_valid_payload(schema_version=1.0)).encode("utf-8"),
        json.dumps(_valid_payload(version=True)).encode("utf-8"),
        json.dumps(_valid_payload(version=1.5)).encode("utf-8"),
        json.dumps(_valid_payload(unknown_field="x")).encode("utf-8"),
        json.dumps(_valid_payload(doc_overrides={"source_url": "http://insecure.example"})).encode("utf-8"),
        json.dumps(_valid_payload(doc_overrides={"source_url": "https://@example.com/doc"})).encode("utf-8"),
        json.dumps(_valid_payload(doc_overrides={"source_url": "https://example.com:99999/doc"})).encode("utf-8"),
        json.dumps(_valid_payload(doc_overrides={"source_url": "https://bad_host!.example/doc"})).encode("utf-8"),
        json.dumps(_valid_payload(doc_overrides={"text": "bad\x00char"})).encode("utf-8"),
        json.dumps(_valid_payload(doc_overrides={"text": "bad\r\nchar"})).encode("utf-8"),
    ],
)
def test_schema_invalid_signed_payloads_rejected(tmp_path, payload_raw):
    from backend.app.db import connect

    db_path, priv, reg = _setup(tmp_path)
    raw = _sign_raw_payload(priv, payload_raw)
    with connect(db_path) as conn:
        with pytest.raises(TrustVerificationError) as exc_info:
            verify_and_import_pack(conn, raw, reg, user_id="reviewer-01", request_id="r5", now=NOW)
        assert exc_info.value.status_code == 422
        assert exc_info.value.code == "SCHEMA_INVALID"
        assert conn.execute("SELECT COUNT(*) FROM packs;").fetchone()[0] == 0


def test_db_r06_deeply_nested_json_rejected_cleanly(tmp_path):
    from backend.app.db import connect

    db_path, priv, reg = _setup(tmp_path)
    nested = b'{"format":"kavach-trustpack/v1","key_id":"k1","payload_b64":"e30=","signature_b64":"AAAA","x":' + (b"[" * 1200) + (b"]" * 1200) + b"}"
    with connect(db_path) as conn:
        with pytest.raises(TrustVerificationError) as exc_info:
            verify_and_import_pack(conn, nested, reg, user_id="reviewer-01", request_id="r6", now=NOW)
        assert exc_info.value.status_code == 400
        assert exc_info.value.code == "MALFORMED_ENVELOPE"

"""TrustPack v1 parsing, Ed25519/SHA-256 verification, and atomic activation (Developer B)."""

from __future__ import annotations

import base64
import hashlib
import ipaddress
import json
import re
import sqlite3
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, field_validator

from backend.app.db import format_policy_ids, record_audit_event, utc_now_iso, write_tx
from backend.app.models import Identifier, PackVersion, VerifiedDoc
from backend.app.services.retrieval import chunk_text

SIGNING_DOMAIN = b"KAVACH-TRUSTPACK-V1\x00"
FORMAT_ID = "kavach-trustpack/v1"
MAX_UPLOAD_BYTES = 1_048_576
MAX_PAYLOAD_BYTES = 524_288
SIGNATURE_BYTES = 64
PUBLIC_KEY_BYTES = 32
MAX_FUTURE_ISSUE_SKEW = timedelta(minutes=5)

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_RFC3339_Z_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?Z$")
_DNS_HOST_RE = re.compile(
    r"^(?=.{1,253}$)(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)*"
    r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$"
)
_CHECK_NAMES = ("signature", "scope", "hashes", "time", "version", "activation")

_SAFE_AUDIT_DETAILS: dict[str, str] = {
    "ACCEPTED": "Package verified and activated.",
    "ALREADY_INSTALLED": "Package version already installed.",
    "MALFORMED_ENVELOPE": "Package envelope rejected.",
    "PAYLOAD_TOO_LARGE": "Package exceeded size limit.",
    "UNKNOWN_KEY": "Unknown signing key rejected.",
    "KEY_DISABLED": "Disabled signing key rejected.",
    "BAD_SIGNATURE": "Signature verification failed.",
    "SCHEMA_INVALID": "Signed payload schema invalid.",
    "KEY_SCOPE_MISMATCH": "Signing key scope mismatch.",
    "HASH_MISMATCH": "Document SHA-256 mismatch.",
    "FUTURE_ISSUE": "Package issue timestamp out of window.",
    "EXPIRED": "Package expired.",
    "VERSION_ROLLBACK": "Version rollback rejected.",
    "VERSION_CONFLICT": "Version conflict rejected.",
    "POLICY_DENIED": "Authorization denied.",
    "STORAGE_ERROR": "Storage or integrity error during activation.",
}


def _safe_audit_detail(reason_code: str) -> str:
    return _SAFE_AUDIT_DETAILS.get(reason_code, "Package operation rejected.")


def _record_and_verify_audit_event(
    conn: sqlite3.Connection,
    *,
    occurred_at: str,
    user_id: str,
    action: str,
    outcome: str,
    reason_code: str,
    pack_ref: str | None,
    policy_id: Sequence[str] | str | None,
    request_id: str,
) -> int:
    before_count = conn.execute(
        """
        SELECT COUNT(*) FROM audit_events
        WHERE request_id = ? AND action = ? AND outcome = ? AND reason_code = ?;
        """,
        (request_id, action, outcome, reason_code),
    ).fetchone()[0]
    audit_id = record_audit_event(
        conn,
        occurred_at=occurred_at,
        user_id=user_id,
        action=action,
        outcome=outcome,
        reason_code=reason_code,
        pack_ref=pack_ref,
        policy_id=policy_id,
        request_id=request_id,
        safe_detail=_safe_audit_detail(reason_code),
    )
    after_count = conn.execute(
        """
        SELECT COUNT(*) FROM audit_events
        WHERE request_id = ? AND action = ? AND outcome = ? AND reason_code = ?;
        """,
        (request_id, action, outcome, reason_code),
    ).fetchone()[0]
    row = conn.execute(
        """
        SELECT user_id, action, outcome, reason_code, pack_ref, policy_id, request_id
        FROM audit_events
        WHERE id = ?;
        """,
        (audit_id,),
    ).fetchone()
    expected_policy = format_policy_ids(policy_id)
    if after_count != before_count + 1 or row != (
        user_id, action, outcome, reason_code, pack_ref, expected_policy, request_id
    ):
        raise TrustVerificationError(
            503, "STORAGE_ERROR", "Audit event persistence postcondition failed."
        )
    return audit_id

CheckState = Literal["passed", "failed", "not_evaluated"]


class TrustRegistryError(Exception):
    """Trusted publisher registry is missing, unreadable, or malformed (HTTP 503)."""


class TrustVerificationError(Exception):
    """Fail-closed TrustPack rejection with HTTP status, code, and safe check states."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        checks: dict[str, CheckState] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.checks = checks


def _new_checks() -> dict[str, CheckState]:
    return {name: "not_evaluated" for name in _CHECK_NAMES}


def _has_surrogate(value: str) -> bool:
    return any(0xD800 <= ord(ch) <= 0xDFFF for ch in value)


def _has_control(value: str, *, allow_tab_lf: bool = False) -> bool:
    for ch in value:
        if unicodedata.category(ch) == "Cc":
            if allow_tab_lf and ch in ("\t", "\n"):
                continue
            return True
    return False


def _validate_plain_str(value: str, *, allow_tab_lf: bool = False) -> str:
    if _has_surrogate(value) or _has_control(value, allow_tab_lf=allow_tab_lf):
        raise ValueError("Disallowed surrogate or control character")
    return value


def _parse_strict_json(raw: bytes, *, expect_object: bool = True) -> Any:
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("Invalid UTF-8") from exc

    def _no_dups(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        obj: dict[str, Any] = {}
        for k, v in pairs:
            if k in obj:
                raise ValueError("Duplicate JSON key")
            if _has_surrogate(k):
                raise ValueError("Lone surrogate in key")
            obj[k] = v
        return obj

    def _no_const(_: str) -> Any:
        raise ValueError("Non-standard JSON constant")

    try:
        parsed = json.loads(text, object_pairs_hook=_no_dups, parse_constant=_no_const)
    except RecursionError as exc:
        raise ValueError("JSON nesting too deep") from exc
    if expect_object and not isinstance(parsed, dict):
        raise ValueError("JSON root must be an object")
    return parsed


def _decode_b64_strict(value: str) -> bytes:
    if not value or any(ch.isspace() for ch in value) or "-" in value or "_" in value:
        raise ValueError("Invalid standard base64")
    try:
        raw_ascii = value.encode("ascii")
        decoded = base64.b64decode(raw_ascii, validate=True)
    except Exception as exc:
        raise ValueError("Invalid base64 encoding") from exc
    if base64.b64encode(decoded).decode("ascii") != value:
        raise ValueError("Non-canonical base64 padding")
    return decoded


def _parse_utc_rfc3339(value: str) -> datetime:
    if not isinstance(value, str) or not _RFC3339_Z_RE.fullmatch(value):
        raise ValueError("Timestamp must be UTC RFC3339 ending in Z")
    return datetime.fromisoformat(value[:-1] + "+00:00").astimezone(timezone.utc)


class _StrictModel(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")


class TrustPackEnvelope(_StrictModel):
    format: Literal["kavach-trustpack/v1"]
    key_id: Identifier
    payload_b64: str = Field(min_length=1)
    signature_b64: str = Field(min_length=1)


class TrustPackDocument(_StrictModel):
    doc_id: Identifier
    title: str = Field(min_length=1, max_length=120)
    source_name: str = Field(min_length=1, max_length=200)
    source_url: str | None
    source_section: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=12_000)
    sha256: str

    @field_validator("title", "source_name", "source_section")
    @classmethod
    def _clean_meta(cls, v: str) -> str:
        return _validate_plain_str(v, allow_tab_lf=False)

    @field_validator("text")
    @classmethod
    def _clean_text(cls, v: str) -> str:
        return _validate_plain_str(v, allow_tab_lf=True)

    @field_validator("source_url")
    @classmethod
    def _check_url(cls, v: str | None) -> str | None:
        if v is None:
            return None
        _validate_plain_str(v, allow_tab_lf=False)
        if len(v) > 500 or any(c.isspace() for c in v):
            raise ValueError("source_url must be null or a valid HTTPS URL <= 500 chars")
        parts = urlsplit(v)
        if parts.scheme != "https" or not parts.netloc or "@" in parts.netloc:
            raise ValueError("source_url must be a valid HTTPS URL without userinfo")
        try:
            _ = parts.port
        except ValueError as exc:
            raise ValueError("Invalid URL port") from exc
        host = parts.hostname
        if not host:
            raise ValueError("Missing URL hostname")
        try:
            ipaddress.ip_address(host)
        except ValueError:
            if not _DNS_HOST_RE.fullmatch(host):
                raise ValueError("Invalid URL hostname") from None
        return v

    @field_validator("sha256")
    @classmethod
    def _check_sha(cls, v: str) -> str:
        if not _SHA256_RE.fullmatch(v):
            raise ValueError("sha256 must be 64 lowercase hex characters")
        return v


class TrustPackPayload(_StrictModel):
    schema_version: Literal[1]
    publisher_id: Identifier
    collection_id: Identifier
    version: PackVersion
    key_id: Identifier
    title: str = Field(min_length=1, max_length=120)
    issued_at: str
    expires_at: str
    access: Literal["public", "reviewer"]
    documents: list[TrustPackDocument] = Field(min_length=1, max_length=30)

    @field_validator("schema_version", mode="before")
    @classmethod
    def _exact_schema_version(cls, v: Any) -> int:
        if type(v) is not int or v != 1:
            raise ValueError("schema_version must be exact integer 1")
        return v

    @field_validator("title")
    @classmethod
    def _clean_title(cls, v: str) -> str:
        return _validate_plain_str(v, allow_tab_lf=False)

    @field_validator("documents")
    @classmethod
    def _unique_doc_ids(cls, docs: list[TrustPackDocument]) -> list[TrustPackDocument]:
        seen: set[str] = set()
        for d in docs:
            if d.doc_id in seen:
                raise ValueError("Duplicate doc_id in package")
            seen.add(d.doc_id)
        return docs


class TrustedPublisherEntry(_StrictModel):
    publisher_id: Identifier
    key_id: Identifier
    public_key_b64: str = Field(min_length=1)
    allowed_collections: list[Identifier] = Field(min_length=1)
    allowed_access: list[Literal["public", "reviewer"]] = Field(min_length=1)
    enabled: bool

    @field_validator("public_key_b64")
    @classmethod
    def _check_pubkey(cls, v: str) -> str:
        raw = _decode_b64_strict(v)
        if len(raw) != PUBLIC_KEY_BYTES:
            raise ValueError("Ed25519 public key must be 32 bytes")
        Ed25519PublicKey.from_public_bytes(raw)
        return v

    def public_key(self) -> Ed25519PublicKey:
        return Ed25519PublicKey.from_public_bytes(_decode_b64_strict(self.public_key_b64))


def load_trust_registry(registry_path: Path) -> dict[str, TrustedPublisherEntry]:
    """Load and strictly validate the local trusted publisher registry."""
    try:
        raw = registry_path.read_bytes()
    except OSError as exc:
        raise TrustRegistryError("Trusted publisher registry unavailable") from exc

    try:
        parsed = _parse_strict_json(raw, expect_object=False)
        if not isinstance(parsed, list):
            raise ValueError("Registry must be a JSON array")
        entries: dict[str, TrustedPublisherEntry] = {}
        for item in parsed:
            if not isinstance(item, dict):
                raise ValueError("Registry entry must be an object")
            entry = TrustedPublisherEntry.model_validate(item)
            if entry.key_id in entries:
                raise ValueError("Duplicate key_id in trust registry")
            entries[entry.key_id] = entry
        return entries
    except (ValueError, ValidationError) as exc:
        raise TrustRegistryError("Trusted publisher registry is malformed") from exc


@dataclass(frozen=True)
class PackSummary:
    id: int
    title: str
    version: int
    access: Literal["public", "reviewer"]
    publisher: str
    issued_at: str
    expires_at: str
    doc_count: int


@dataclass(frozen=True)
class ImportOutcome:
    status_code: int
    reason: Literal["ACCEPTED", "ALREADY_INSTALLED"]
    pack: PackSummary
    checks: dict[str, CheckState]


@dataclass(frozen=True)
class VerifiedPackRecord:
    pack_id: int
    publisher_id: str
    collection_id: str
    version: int
    title: str
    access: Literal["public", "reviewer"]
    issued_at: str
    expires_at: str
    payload_digest: str
    active: bool
    valid: bool
    documents: list[VerifiedDoc]


def _verify_envelope_and_payload(
    raw_bytes: bytes,
    registry: dict[str, TrustedPublisherEntry],
    *,
    now: datetime,
    checks: dict[str, CheckState],
) -> tuple[TrustPackEnvelope, bytes, TrustPackPayload, str]:
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise TrustVerificationError(413, "PAYLOAD_TOO_LARGE", "Package exceeds maximum upload size.")

    try:
        env_dict = _parse_strict_json(raw_bytes, expect_object=True)
        envelope = TrustPackEnvelope.model_validate(env_dict)
        payload_bytes = _decode_b64_strict(envelope.payload_b64)
        signature_bytes = _decode_b64_strict(envelope.signature_b64)
    except (ValueError, ValidationError) as exc:
        raise TrustVerificationError(400, "MALFORMED_ENVELOPE", "Package envelope is malformed.") from exc

    if len(payload_bytes) > MAX_PAYLOAD_BYTES:
        raise TrustVerificationError(413, "PAYLOAD_TOO_LARGE", "Decoded payload exceeds size limit.")

    entry = registry.get(envelope.key_id)
    if entry is None:
        checks["signature"] = "failed"
        raise TrustVerificationError(422, "UNKNOWN_KEY", "Signing key is not in the trust registry.", checks)
    if not entry.enabled:
        checks["signature"] = "failed"
        raise TrustVerificationError(422, "KEY_DISABLED", "Signing key is disabled.", checks)
    if len(signature_bytes) != SIGNATURE_BYTES:
        checks["signature"] = "failed"
        raise TrustVerificationError(422, "BAD_SIGNATURE", "The package signature could not be verified.", checks)

    try:
        entry.public_key().verify(signature_bytes, SIGNING_DOMAIN + payload_bytes)
    except InvalidSignature as exc:
        checks["signature"] = "failed"
        raise TrustVerificationError(422, "BAD_SIGNATURE", "The package signature could not be verified.", checks) from exc
    checks["signature"] = "passed"

    try:
        payload_dict = _parse_strict_json(payload_bytes, expect_object=True)
        payload = TrustPackPayload.model_validate(payload_dict)
        issued_dt = _parse_utc_rfc3339(payload.issued_at)
        expires_dt = _parse_utc_rfc3339(payload.expires_at)
        if issued_dt >= expires_dt:
            raise ValueError("issued_at must precede expires_at")
    except (ValueError, ValidationError) as exc:
        raise TrustVerificationError(422, "SCHEMA_INVALID", "Signed payload failed schema validation.", checks) from exc

    if (
        payload.key_id != envelope.key_id
        or payload.publisher_id != entry.publisher_id
        or payload.collection_id not in entry.allowed_collections
        or payload.access not in entry.allowed_access
    ):
        checks["scope"] = "failed"
        raise TrustVerificationError(
            422, "KEY_SCOPE_MISMATCH", "Signing key is not authorized for this publisher, collection, or access level.", checks
        )
    checks["scope"] = "passed"

    for doc in payload.documents:
        actual_sha = hashlib.sha256(doc.text.encode("utf-8")).hexdigest()
        if actual_sha != doc.sha256:
            checks["hashes"] = "failed"
            raise TrustVerificationError(422, "HASH_MISMATCH", "Document integrity hash mismatch.", checks)
    checks["hashes"] = "passed"

    if issued_dt > now + MAX_FUTURE_ISSUE_SKEW:
        checks["time"] = "failed"
        raise TrustVerificationError(422, "FUTURE_ISSUE", "Package issue timestamp is too far in the future.", checks)
    if now >= expires_dt:
        checks["time"] = "failed"
        raise TrustVerificationError(422, "EXPIRED", "Package has expired.", checks)
    checks["time"] = "passed"

    payload_digest = hashlib.sha256(payload_bytes).hexdigest()
    return envelope, payload_bytes, payload, payload_digest


def verify_and_import_pack(
    conn: sqlite3.Connection,
    raw_bytes: bytes,
    registry: dict[str, TrustedPublisherEntry],
    *,
    user_id: str,
    request_id: str,
    policy_id: Sequence[str] | str | None = None,
    revalidate_before_activate: Callable[[], None] | None = None,
    registry_path: Path | None = None,
    clock: Callable[[], datetime] | None = None,
    now: datetime | None = None,
) -> ImportOutcome:
    """Verify a TrustPack fail-closed and atomically activate it in SQLite."""
    current_now = clock() if clock is not None else (now if now is not None else datetime.now(timezone.utc))
    now_iso = utc_now_iso(current_now)
    checks = _new_checks()

    try:
        envelope, payload_bytes, payload, payload_digest = _verify_envelope_and_payload(
            raw_bytes, registry, now=current_now, checks=checks
        )
        signature_bytes = _decode_b64_strict(envelope.signature_b64)
    except TrustVerificationError as exc:
        _record_rejection_best_effort(
            conn, now_iso=now_iso, user_id=user_id, reason_code=exc.code,
            pack_ref=None, policy_id=policy_id, request_id=request_id, safe_detail=exc.message,
        )
        raise

    pack_ref = f"{payload.publisher_id}:{payload.collection_id}:{payload.version}"
    issued_dt = _parse_utc_rfc3339(payload.issued_at)
    expires_dt = _parse_utc_rfc3339(payload.expires_at)

    try:
        with write_tx(conn):
            if revalidate_before_activate is not None:
                revalidate_before_activate()

            # DB-R03: Re-check live registry & UTC clock inside the write transaction before activation.
            activation_now = clock() if clock is not None else (
                now if now is not None else datetime.now(timezone.utc)
            )
            activation_iso = utc_now_iso(activation_now)
            if issued_dt > activation_now + MAX_FUTURE_ISSUE_SKEW:
                checks["time"] = "failed"
                raise TrustVerificationError(
                    422, "FUTURE_ISSUE", "Package issue timestamp is too far in the future.", checks
                )
            if activation_now >= expires_dt:
                checks["time"] = "failed"
                raise TrustVerificationError(422, "EXPIRED", "Package has expired.", checks)

            if registry_path is not None:
                live_registry = load_trust_registry(registry_path)
                live_entry = live_registry.get(envelope.key_id)
                if live_entry is None:
                    checks["signature"] = "failed"
                    raise TrustVerificationError(
                        422, "UNKNOWN_KEY", "Signing key is no longer in the trust registry.", checks
                    )
                if not live_entry.enabled:
                    checks["signature"] = "failed"
                    raise TrustVerificationError(
                        422, "KEY_DISABLED", "Signing key was disabled before activation.", checks
                    )
                try:
                    live_entry.public_key().verify(signature_bytes, SIGNING_DOMAIN + payload_bytes)
                except InvalidSignature as exc:
                    checks["signature"] = "failed"
                    raise TrustVerificationError(
                        422,
                        "BAD_SIGNATURE",
                        "The package signature could not be verified against the live public key.",
                        checks,
                    ) from exc
                if (
                    payload.publisher_id != live_entry.publisher_id
                    or payload.collection_id not in live_entry.allowed_collections
                    or payload.access not in live_entry.allowed_access
                ):
                    checks["scope"] = "failed"
                    raise TrustVerificationError(
                        422,
                        "KEY_SCOPE_MISMATCH",
                        "Signing key scope changed before activation.",
                        checks,
                    )

            effective_registry = live_registry if registry_path is not None else registry

            # DB-R02: Verify collection pointer & retained history consistency before any version/FTS decision.
            cross_ptr = conn.execute(
                """
                SELECT 1
                FROM collections AS col
                JOIN packs AS p ON p.id = col.current_pack_id
                WHERE (p.publisher_id = ? AND p.collection_id = ?)
                  AND (col.publisher_id != p.publisher_id OR col.collection_id != p.collection_id);
                """,
                (payload.publisher_id, payload.collection_id),
            ).fetchone()
            if cross_ptr is not None:
                raise TrustVerificationError(
                    503, "STORAGE_ERROR", "Inconsistent cross-collection pointer.", checks
                )

            col_row = conn.execute(
                "SELECT current_pack_id, highest_version FROM collections WHERE publisher_id = ? AND collection_id = ?;",
                (payload.publisher_id, payload.collection_id),
            ).fetchone()

            old_pack_id: int | None = None
            if col_row is None:
                orphan = conn.execute(
                    "SELECT 1 FROM packs WHERE publisher_id = ? AND collection_id = ?;",
                    (payload.publisher_id, payload.collection_id),
                ).fetchone()
                if orphan is not None:
                    raise TrustVerificationError(
                        503, "STORAGE_ERROR", "Retained package history without collection pointer.", checks
                    )
            else:
                old_pack_id, highest_version = col_row
                ptr_row = conn.execute(
                    """
                    SELECT publisher_id, collection_id, version, payload_digest,
                           title, access, issued_at, expires_at, envelope
                    FROM packs
                    WHERE id = ?;
                    """,
                    (old_pack_id,),
                ).fetchone()
                if ptr_row is None:
                    raise TrustVerificationError(
                        503, "STORAGE_ERROR", "Collection pointer does not resolve to an existing package.", checks
                    )
                (
                    ex_pub, ex_col, ex_ver, existing_digest,
                    ex_title, ex_access, ex_issued, ex_expires, ex_envelope,
                ) = ptr_row
                if (ex_pub, ex_col, ex_ver) != (payload.publisher_id, payload.collection_id, highest_version):
                    raise TrustVerificationError(
                        503, "STORAGE_ERROR", "Collection pointer does not match its identity or high-water mark.", checks
                    )
                newer_retained = conn.execute(
                    "SELECT 1 FROM packs WHERE publisher_id = ? AND collection_id = ? AND version > ?;",
                    (payload.publisher_id, payload.collection_id, highest_version),
                ).fetchone()
                if newer_retained is not None:
                    raise TrustVerificationError(
                        503, "STORAGE_ERROR", "Retained package version exceeds collection high-water mark.", checks
                    )

                if payload.version < highest_version:
                    checks["version"] = "failed"
                    raise TrustVerificationError(
                        409, "VERSION_ROLLBACK", "Package version is older than the installed version.", checks
                    )
                if payload.version == highest_version:
                    if existing_digest == payload_digest:
                        # DB-R09: Verify installed envelope, documents, chunks, FTS, and metadata before 200.
                        try:
                            _ex_env, _ex_pbytes, ex_payload, ex_computed_digest = _verify_envelope_and_payload(
                                bytes(ex_envelope), effective_registry, now=activation_now, checks=_new_checks()
                            )
                        except TrustVerificationError as exc:
                            raise TrustVerificationError(
                                503, "STORAGE_ERROR", "Installed package envelope integrity mismatch.", checks
                            ) from exc

                        if (
                            ex_computed_digest != existing_digest
                            or ex_payload != payload
                            or ex_title != payload.title
                            or ex_access != payload.access
                            or ex_issued != payload.issued_at
                            or ex_expires != payload.expires_at
                        ):
                            raise TrustVerificationError(
                                503, "STORAGE_ERROR", "Installed package metadata integrity mismatch.", checks
                            )

                        db_docs = conn.execute(
                            """
                            SELECT id, doc_id, title, source_name, source_url, source_section, text, sha256
                            FROM documents
                            WHERE pack_id = ?
                            ORDER BY id;
                            """,
                            (old_pack_id,),
                        ).fetchall()
                        if len(db_docs) != len(payload.documents):
                            raise TrustVerificationError(
                                503, "STORAGE_ERROR", "Installed document count mismatch.", checks
                            )
                        for db_doc, signed_doc in zip(db_docs, payload.documents):
                            doc_pk, d_id, d_title, d_sname, d_surl, d_ssec, d_text, d_sha = db_doc
                            if (d_id, d_title, d_sname, d_surl, d_ssec, d_text, d_sha) != (
                                signed_doc.doc_id, signed_doc.title, signed_doc.source_name,
                                signed_doc.source_url, signed_doc.source_section,
                                signed_doc.text, signed_doc.sha256,
                            ):
                                raise TrustVerificationError(
                                    503, "STORAGE_ERROR", "Installed document integrity mismatch.", checks
                                )
                            expected_chunks = chunk_text(signed_doc.text)
                            db_chunks = conn.execute(
                                """
                                SELECT c.id, c.chunk_no, c.text, c.start_offset, c.end_offset,
                                       f.chunk_id, f.title, f.text
                                FROM chunks AS c
                                LEFT JOIN chunks_fts AS f ON f.rowid = c.id
                                WHERE c.document_id = ?
                                ORDER BY c.chunk_no;
                                """,
                                (doc_pk,),
                            ).fetchall()
                            if len(db_chunks) != len(expected_chunks):
                                raise TrustVerificationError(
                                    503, "STORAGE_ERROR", "Installed chunk index integrity mismatch.", checks
                                )
                            for db_c, exp_c in zip(db_chunks, expected_chunks):
                                cid, cno, ctext, cstart, cend, f_cid, f_title, f_text = db_c
                                if (
                                    (cno, ctext, cstart, cend) != (
                                        exp_c.chunk_no, exp_c.text, exp_c.start_offset, exp_c.end_offset
                                    )
                                    or f_cid != cid
                                    or f_title != signed_doc.title
                                    or f_text != exp_c.text
                                ):
                                    raise TrustVerificationError(
                                        503, "STORAGE_ERROR", "Installed FTS index integrity mismatch.", checks
                                    )

                        checks["version"] = "passed"
                        try:
                            _record_and_verify_audit_event(
                                conn, occurred_at=activation_iso, user_id=user_id, action="ImportPack",
                                outcome="accepted", reason_code="ALREADY_INSTALLED",
                                pack_ref=pack_ref, policy_id=policy_id, request_id=request_id,
                            )
                        except TrustVerificationError as exc:
                            raise TrustVerificationError(503, "STORAGE_ERROR", exc.message, checks) from exc
                        return ImportOutcome(
                            status_code=200,
                            reason="ALREADY_INSTALLED",
                            pack=PackSummary(
                                id=old_pack_id, title=payload.title, version=payload.version,
                                access=payload.access, publisher=payload.publisher_id,
                                issued_at=payload.issued_at, expires_at=payload.expires_at,
                                doc_count=len(payload.documents),
                            ),
                            checks=checks,
                        )
                    checks["version"] = "failed"
                    raise TrustVerificationError(
                        409, "VERSION_CONFLICT", "A different package is already installed for this version.", checks
                    )

            checks["version"] = "passed"

            cur = conn.execute(
                """
                INSERT INTO packs(
                    publisher_id, collection_id, version, key_id, title, access,
                    issued_at, expires_at, payload_digest, envelope, imported_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    payload.publisher_id, payload.collection_id, payload.version,
                    envelope.key_id, payload.title, payload.access,
                    payload.issued_at, payload.expires_at, payload_digest,
                    sqlite3.Binary(raw_bytes), activation_iso,
                ),
            )
            pack_id = int(cur.lastrowid)

            if old_pack_id is not None:
                conn.execute(
                    """
                    DELETE FROM chunks_fts
                    WHERE rowid IN (
                        SELECT c.id FROM chunks AS c
                        JOIN documents AS d ON d.id = c.document_id
                        WHERE d.pack_id = ?
                    );
                    """,
                    (old_pack_id,),
                )

            expected_chunk_count = 0
            for doc in payload.documents:
                doc_cur = conn.execute(
                    """
                    INSERT INTO documents(
                        pack_id, doc_id, title, source_name, source_url,
                        source_section, text, sha256
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        pack_id, doc.doc_id, doc.title, doc.source_name, doc.source_url,
                        doc.source_section, doc.text, doc.sha256,
                    ),
                )
                document_id = int(doc_cur.lastrowid)
                for chunk in chunk_text(doc.text):
                    expected_chunk_count += 1
                    c_cur = conn.execute(
                        """
                        INSERT INTO chunks(document_id, chunk_no, text, start_offset, end_offset)
                        VALUES (?, ?, ?, ?, ?);
                        """,
                        (document_id, chunk.chunk_no, chunk.text, chunk.start_offset, chunk.end_offset),
                    )
                    chunk_id = int(c_cur.lastrowid)
                    conn.execute(
                        "INSERT INTO chunks_fts(rowid, chunk_id, title, text) VALUES (?, ?, ?, ?);",
                        (chunk_id, chunk_id, doc.title, chunk.text),
                    )

            conn.execute(
                """
                INSERT INTO collections(publisher_id, collection_id, current_pack_id, highest_version)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(publisher_id, collection_id) DO UPDATE SET
                    current_pack_id = excluded.current_pack_id,
                    highest_version = excluded.highest_version;
                """,
                (payload.publisher_id, payload.collection_id, pack_id, payload.version),
            )

            try:
                _record_and_verify_audit_event(
                    conn, occurred_at=activation_iso, user_id=user_id, action="ImportPack",
                    outcome="accepted", reason_code="ACCEPTED", pack_ref=pack_ref,
                    policy_id=policy_id, request_id=request_id,
                )
            except TrustVerificationError as exc:
                checks["activation"] = "failed"
                raise TrustVerificationError(503, "STORAGE_ERROR", exc.message, checks) from exc

            # DB-R07: Verify all required activation mutations persisted before committing.
            stored_pack = conn.execute(
                "SELECT payload_digest FROM packs WHERE id = ?;", (pack_id,)
            ).fetchone()
            stored_col = conn.execute(
                "SELECT current_pack_id, highest_version FROM collections WHERE publisher_id = ? AND collection_id = ?;",
                (payload.publisher_id, payload.collection_id),
            ).fetchone()
            stored_docs = conn.execute(
                "SELECT COUNT(*) FROM documents WHERE pack_id = ?;", (pack_id,)
            ).fetchone()[0]
            stored_chunks = conn.execute(
                "SELECT COUNT(*) FROM chunks c JOIN documents d ON d.id = c.document_id WHERE d.pack_id = ?;",
                (pack_id,),
            ).fetchone()[0]
            stored_fts = conn.execute(
                "SELECT COUNT(*) FROM chunks_fts f JOIN chunks c ON c.id = f.rowid "
                "JOIN documents d ON d.id = c.document_id WHERE d.pack_id = ?;",
                (pack_id,),
            ).fetchone()[0]
            if (
                stored_pack is None
                or stored_pack[0] != payload_digest
                or stored_col != (pack_id, payload.version)
                or stored_docs != len(payload.documents)
                or stored_chunks != expected_chunk_count
                or stored_fts != expected_chunk_count
            ):
                checks["activation"] = "failed"
                raise TrustVerificationError(
                    503, "STORAGE_ERROR", "Package activation postcondition failed.", checks
                )

            checks["activation"] = "passed"
            return ImportOutcome(
                status_code=201,
                reason="ACCEPTED",
                pack=PackSummary(
                    id=pack_id, title=payload.title, version=payload.version,
                    access=payload.access, publisher=payload.publisher_id,
                    issued_at=payload.issued_at, expires_at=payload.expires_at,
                    doc_count=len(payload.documents),
                ),
                checks=checks,
            )
    except TrustVerificationError as exc:
        _record_rejection_best_effort(
            conn, now_iso=now_iso, user_id=user_id, reason_code=exc.code,
            pack_ref=pack_ref, policy_id=policy_id, request_id=request_id, safe_detail=exc.message,
        )
        raise
    except TrustRegistryError as exc:
        checks["activation"] = "failed"
        _record_rejection_best_effort(
            conn, now_iso=now_iso, user_id=user_id, reason_code="STORAGE_ERROR",
            pack_ref=pack_ref, policy_id=policy_id, request_id=request_id,
            safe_detail="Trust registry unavailable during activation.",
        )
        raise TrustVerificationError(503, "STORAGE_ERROR", "Trust registry unavailable during activation.", checks) from exc
    except sqlite3.DatabaseError as exc:
        checks["activation"] = "failed"
        _record_rejection_best_effort(
            conn, now_iso=now_iso, user_id=user_id, reason_code="STORAGE_ERROR",
            pack_ref=pack_ref, policy_id=policy_id, request_id=request_id,
            safe_detail="Storage error during activation.",
        )
        raise TrustVerificationError(503, "STORAGE_ERROR", "Storage error during package activation.", checks) from exc


def _record_rejection_best_effort(
    conn: sqlite3.Connection,
    *,
    now_iso: str,
    user_id: str,
    reason_code: str,
    pack_ref: str | None,
    policy_id: Sequence[str] | str | None,
    request_id: str,
    safe_detail: str,
) -> None:
    try:
        with write_tx(conn):
            record_audit_event(
                conn, occurred_at=now_iso, user_id=user_id, action="ImportPack",
                outcome="rejected", reason_code=reason_code, pack_ref=pack_ref,
                policy_id=policy_id, request_id=request_id, safe_detail=_safe_audit_detail(reason_code),
            )
    except sqlite3.DatabaseError:
        pass


def load_verified_current_packs(
    conn: sqlite3.Connection,
    registry: dict[str, TrustedPublisherEntry],
    *,
    now: datetime | None = None,
) -> list[VerifiedPackRecord]:
    """Re-verify current active packs against stored envelopes, registry, and clock."""
    current_now = now if now is not None else datetime.now(timezone.utc)
    rows = conn.execute(
        """
        SELECT p.id, p.publisher_id, p.collection_id, p.version, p.key_id,
               p.title, p.access, p.issued_at, p.expires_at, p.payload_digest,
               p.envelope, col.highest_version, col.publisher_id, col.collection_id
        FROM collections AS col
        JOIN packs AS p ON p.id = col.current_pack_id
        ORDER BY p.id;
        """
    ).fetchall()

    results: list[VerifiedPackRecord] = []
    for row in rows:
        (
            pack_id, publisher_id, collection_id, version, key_id,
            title, access, issued_at, expires_at, payload_digest,
            envelope_blob, highest_version, col_pub, col_id,
        ) = row

        valid = True
        verified_docs: list[VerifiedDoc] = []
        active = (
            publisher_id == col_pub
            and collection_id == col_id
            and version == highest_version
            and not conn.execute(
                "SELECT 1 FROM packs WHERE publisher_id = ? AND collection_id = ? AND version > ?;",
                (publisher_id, collection_id, highest_version),
            ).fetchone()
        )

        try:
            checks = _new_checks()
            _env, _pbytes, payload, computed_digest = _verify_envelope_and_payload(
                bytes(envelope_blob), registry, now=current_now, checks=checks
            )
            if (
                computed_digest != payload_digest
                or payload.publisher_id != publisher_id
                or payload.collection_id != collection_id
                or payload.version != version
                or payload.key_id != key_id
                or payload.title != title
                or payload.access != access
                or payload.issued_at != issued_at
                or payload.expires_at != expires_at
            ):
                valid = False
            else:
                db_docs = conn.execute(
                    """
                    SELECT id, doc_id, title, source_name, source_url, source_section, text, sha256
                    FROM documents
                    WHERE pack_id = ?
                    ORDER BY id;
                    """,
                    (pack_id,),
                ).fetchall()
                if len(db_docs) != len(payload.documents):
                    valid = False
                else:
                    for db_row, signed_doc in zip(db_docs, payload.documents):
                        db_id, d_id, d_title, d_sname, d_surl, d_ssec, d_text, d_sha = db_row
                        if (d_id, d_title, d_sname, d_surl, d_ssec, d_text, d_sha) != (
                            signed_doc.doc_id, signed_doc.title, signed_doc.source_name,
                            signed_doc.source_url, signed_doc.source_section,
                            signed_doc.text, signed_doc.sha256,
                        ):
                            valid = False
                            break
                        verified_docs.append(
                            VerifiedDoc(
                                document_id=db_id,
                                pack_id=pack_id,
                                version=version,
                                doc_id=signed_doc.doc_id,
                                title=signed_doc.title,
                                source_name=signed_doc.source_name,
                                source_url=signed_doc.source_url,
                                source_section=signed_doc.source_section,
                                text=signed_doc.text,
                            )
                        )
        except TrustVerificationError:
            valid = False
            verified_docs = []

        results.append(
            VerifiedPackRecord(
                pack_id=pack_id,
                publisher_id=publisher_id,
                collection_id=collection_id,
                version=version,
                title=title,
                access=access,
                issued_at=issued_at,
                expires_at=expires_at,
                payload_digest=payload_digest,
                active=bool(active),
                valid=valid,
                documents=verified_docs if (active and valid) else [],
            )
        )

    return results

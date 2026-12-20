"""SQLite storage, schema migrations, transactions, and FTS5 maintenance (Developer B).

All database writes—including pack activation, chunk persistence, FTS5 indexing,
session invalidation, and audit logging—live here. Retrieval (Developer A)
only receives short-lived read snapshots.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import sqlite3
import unicodedata
from collections.abc import Callable, Iterator, Sequence
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.app.services.retrieval import chunk_text

SCHEMA_USER_VERSION = 1

_POLICY_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_UTC_RFC3339_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?Z$")

_EXPECTED_TABLES: dict[str, set[str]] = {
    "users": {"id", "username", "password_hash", "role", "enabled"},
    "sessions": {"token_hash", "user_id", "expires_at", "csrf_hash"},
    "packs": {
        "id", "publisher_id", "collection_id", "version", "key_id", "title",
        "access", "issued_at", "expires_at", "payload_digest", "envelope", "imported_at",
    },
    "collections": {"publisher_id", "collection_id", "current_pack_id", "highest_version"},
    "documents": {
        "id", "pack_id", "doc_id", "title", "source_name", "source_url",
        "source_section", "text", "sha256",
    },
    "chunks": {"id", "document_id", "chunk_no", "text", "start_offset", "end_offset"},
    "chunks_fts": {"chunk_id", "title", "text"},
    "audit_events": {
        "id", "occurred_at", "user_id", "action", "outcome", "reason_code",
        "pack_ref", "policy_id", "request_id", "safe_detail",
    },
}

_REQUIRED_PK_NOTNULL: dict[str, str] = {
    "users": "id",
    "sessions": "token_hash",
}

_REQUIRED_FKS: dict[str, set[str]] = {
    "sessions": {"users"},
    "collections": {"packs"},
    "documents": {"packs"},
    "chunks": {"documents"},
}

_SCHEMA_SQL = f"""
PRAGMA user_version = {SCHEMA_USER_VERSION};

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY NOT NULL,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('reader', 'reviewer')),
    enabled INTEGER NOT NULL CHECK (enabled IN (0, 1))
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY NOT NULL,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at TEXT NOT NULL,
    csrf_hash TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_expires_at ON sessions(expires_at);

CREATE TABLE IF NOT EXISTS packs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    publisher_id TEXT NOT NULL,
    collection_id TEXT NOT NULL,
    version INTEGER NOT NULL CHECK (version >= 1 AND version <= 1000000),
    key_id TEXT NOT NULL,
    title TEXT NOT NULL,
    access TEXT NOT NULL CHECK (access IN ('public', 'reviewer')),
    issued_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    payload_digest TEXT NOT NULL,
    envelope BLOB NOT NULL,
    imported_at TEXT NOT NULL,
    UNIQUE (publisher_id, collection_id, version)
);

CREATE TABLE IF NOT EXISTS collections (
    publisher_id TEXT NOT NULL,
    collection_id TEXT NOT NULL,
    current_pack_id INTEGER NOT NULL REFERENCES packs(id),
    highest_version INTEGER NOT NULL CHECK (highest_version >= 1),
    PRIMARY KEY (publisher_id, collection_id)
);

CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    pack_id INTEGER NOT NULL REFERENCES packs(id),
    doc_id TEXT NOT NULL,
    title TEXT NOT NULL,
    source_name TEXT NOT NULL,
    source_url TEXT,
    source_section TEXT NOT NULL,
    text TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    UNIQUE (pack_id, doc_id)
);

CREATE TABLE IF NOT EXISTS chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL REFERENCES documents(id),
    chunk_no INTEGER NOT NULL CHECK (chunk_no >= 0),
    text TEXT NOT NULL,
    start_offset INTEGER NOT NULL CHECK (start_offset >= 0),
    end_offset INTEGER NOT NULL CHECK (end_offset > start_offset),
    UNIQUE (document_id, chunk_no)
);

CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
    chunk_id UNINDEXED,
    title,
    text
);

CREATE TABLE IF NOT EXISTS audit_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    occurred_at TEXT NOT NULL,
    user_id TEXT,
    action TEXT NOT NULL,
    outcome TEXT NOT NULL,
    reason_code TEXT NOT NULL,
    pack_ref TEXT,
    policy_id TEXT,
    request_id TEXT NOT NULL,
    safe_detail TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_audit_events_id_desc ON audit_events(id DESC);
"""


def utc_now_iso(now: datetime | None = None) -> str:
    """Format a UTC instant as an RFC3339 ``Z`` string."""
    dt = now if now is not None else datetime.now(timezone.utc)
    if dt.tzinfo is None:
        raise ValueError("UTC timestamp must be timezone-aware")
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_utc_instant(value: str) -> datetime | None:
    if type(value) is not str or not _UTC_RFC3339_RE.fullmatch(value):
        return None
    try:
        return datetime.fromisoformat(value[:-1] + "+00:00").astimezone(timezone.utc)
    except ValueError:
        return None


def connect(db_path: Path, *, readonly: bool = False) -> sqlite3.Connection:
    """Open a short-lived SQLite connection with required PRAGMAs."""
    if readonly:
        uri = f"{db_path.resolve().as_uri()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, isolation_level=None, timeout=5.0)
    else:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(db_path, isolation_level=None, timeout=5.0)

    conn.execute("PRAGMA foreign_keys = ON;")
    fk_row = conn.execute("PRAGMA foreign_keys;").fetchone()
    if not fk_row or fk_row[0] != 1:
        conn.close()
        raise sqlite3.DatabaseError("SQLite foreign_keys pragma could not be enabled")
    conn.execute("PRAGMA busy_timeout = 5000;")
    if not readonly:
        try:
            conn.execute("PRAGMA journal_mode = WAL;")
        except sqlite3.DatabaseError:
            pass
    return conn


def connection_factory(db_path: Path, *, readonly: bool = False) -> Callable[[], sqlite3.Connection]:
    """Return a zero-arg connection factory compatible with AuthService."""
    return lambda: connect(db_path, readonly=readonly)


@contextmanager
def write_tx(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Protect a write unit (including COMMIT) with ``BEGIN IMMEDIATE`` and atomic rollback."""
    conn.execute("BEGIN IMMEDIATE;")
    try:
        yield conn
        conn.execute("COMMIT;")
    except BaseException:
        if conn.in_transaction:
            try:
                conn.execute("ROLLBACK;")
            except sqlite3.Error:
                pass
        raise


@contextmanager
def read_snapshot(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Open a consistent read snapshot (``BEGIN DEFERRED``) and always end it."""
    conn.execute("BEGIN DEFERRED;")
    try:
        yield conn
    finally:
        if conn.in_transaction:
            try:
                conn.execute("ROLLBACK;")
            except sqlite3.Error:
                pass


def _validate_schema(conn: sqlite3.Connection, *, require_all: bool = False) -> None:
    rows = conn.execute(
        "SELECT name, sql FROM sqlite_master WHERE type IN ('table', 'view');"
    ).fetchall()
    existing = {row[0]: (row[1] or "") for row in rows}
    if not existing:
        if require_all:
            raise sqlite3.DatabaseError("Database schema was not initialized")
        return

    uv = conn.execute("PRAGMA user_version;").fetchone()
    if not uv or uv[0] not in (0, SCHEMA_USER_VERSION):
        raise sqlite3.DatabaseError("Incompatible database schema version")
    if require_all and uv[0] != SCHEMA_USER_VERSION:
        raise sqlite3.DatabaseError("Database schema version mismatch")

    # Reject partial or legacy unversioned tables that lack required constraints.
    for table, expected_cols in _EXPECTED_TABLES.items():
        if table not in existing:
            raise sqlite3.DatabaseError(f"Missing required table: {table}")
        info = conn.execute(f"PRAGMA table_info({table});").fetchall()
        cols = {row[1] for row in info}
        if not expected_cols.issubset(cols):
            raise sqlite3.DatabaseError(f"Incompatible columns in table: {table}")
        if table in _REQUIRED_PK_NOTNULL:
            pk_col = _REQUIRED_PK_NOTNULL[table]
            pk_rows = [row for row in info if row[1] == pk_col]
            if not pk_rows or pk_rows[0][3] != 1 or pk_rows[0][5] <= 0:
                raise sqlite3.DatabaseError(
                    f"Incompatible primary key constraints on {table}.{pk_col}"
                )
        if table in _REQUIRED_FKS:
            fk_targets = {row[2] for row in conn.execute(f"PRAGMA foreign_key_list({table});").fetchall()}
            if not _REQUIRED_FKS[table].issubset(fk_targets):
                raise sqlite3.DatabaseError(f"Missing foreign key constraints on {table}")

    if "fts5" not in existing["chunks_fts"].lower():
        raise sqlite3.DatabaseError("chunks_fts must be an FTS5 virtual table")

    # Verify unique indexes on packs(publisher_id, collection_id, version) and users(username).
    for table, required_cols in (
        ("users", {"username"}),
        ("packs", {"publisher_id", "collection_id", "version"}),
        ("documents", {"pack_id", "doc_id"}),
        ("chunks", {"document_id", "chunk_no"}),
    ):
        found = False
        for idx in conn.execute(f"PRAGMA index_list({table});").fetchall():
            if idx[2] == 1:  # unique
                idx_cols = {c[2] for c in conn.execute(f"PRAGMA index_info({idx[1]});").fetchall()}
                if idx_cols == required_cols:
                    found = True
                    break
        if not found:
            raise sqlite3.DatabaseError(f"Missing required unique constraint on {table}")


def init_db(db_path: Path, *, invalidate_sessions: bool = True) -> None:
    """Create schema if absent, verify compatibility, and close the owned connection."""
    with closing(connect(db_path)) as conn:
        _validate_schema(conn, require_all=False)
        conn.executescript(_SCHEMA_SQL)
        _validate_schema(conn, require_all=True)
        if invalidate_sessions:
            with write_tx(conn):
                conn.execute("DELETE FROM sessions;")


def delete_expired_sessions(conn: sqlite3.Connection, now_iso: str) -> int:
    """Delete expired or malformed sessions using parsed UTC instants."""
    now_dt = _parse_utc_instant(now_iso)
    if now_dt is None:
        raise ValueError("now_iso must be a valid UTC RFC3339 Z timestamp")
    rows = conn.execute("SELECT token_hash, expires_at FROM sessions;").fetchall()
    expired = [
        (token_hash,)
        for token_hash, exp_str in rows
        if (exp_dt := _parse_utc_instant(exp_str)) is None or exp_dt <= now_dt
    ]
    if not expired:
        return 0
    cur = conn.executemany("DELETE FROM sessions WHERE token_hash = ?;", expired)
    return cur.rowcount


def _extract_signed_payload_unverified(envelope_blob: bytes, expected_digest: str) -> dict[str, Any] | None:
    """Decode envelope payload and verify its SHA-256 against expected_digest."""
    try:
        env = json.loads(envelope_blob.decode("utf-8"))
        if not isinstance(env, dict) or not isinstance(env.get("payload_b64"), str):
            return None
        payload_bytes = base64.b64decode(env["payload_b64"].encode("ascii"), validate=True)
        if hashlib.sha256(payload_bytes).hexdigest() != expected_digest:
            return None
        payload = json.loads(payload_bytes.decode("utf-8"))
        return payload if isinstance(payload, dict) else None
    except Exception:
        return None


def rebuild_fts_from_active(
    conn: sqlite3.Connection,
    *,
    registry: dict[str, Any] | None = None,
    now: datetime | None = None,
) -> int:
    """Rebuild ``chunks_fts`` solely from verified active, consistent, eligible content.

    Caller owns the ``write_tx(conn)``. When ``registry`` is provided, verifies
    Ed25519 signatures, scope, and expiry via ``load_verified_current_packs``.
    Always validates signed metadata, document fields, and chunk bindings before
    inserting signed titles and slices.
    """
    conn.execute("DELETE FROM chunks_fts;")
    current_now = now if now is not None else datetime.now(timezone.utc)

    if registry is not None:
        from backend.app.services.trust import load_verified_current_packs

        verified_packs = load_verified_current_packs(conn, registry, now=current_now)
        eligible_packs = [p for p in verified_packs if p.active and p.valid and p.documents]
    else:
        eligible_packs = []

    rows_to_insert: list[tuple[int, int, str, str]] = []

    if registry is not None:
        for pack in eligible_packs:
            pack_rows: list[tuple[int, int, str, str]] = []
            pack_ok = True
            for doc in pack.documents:
                expected_chunks = chunk_text(doc.text)
                db_chunks = conn.execute(
                    """
                    SELECT id, chunk_no, text, start_offset, end_offset
                    FROM chunks
                    WHERE document_id = ?
                    ORDER BY chunk_no;
                    """,
                    (doc.document_id,),
                ).fetchall()
                if len(db_chunks) != len(expected_chunks):
                    pack_ok = False
                    break
                for db_c, exp_c in zip(db_chunks, expected_chunks):
                    cid, cno, ctext, cstart, cend = db_c
                    if (cno, ctext, cstart, cend) != (
                        exp_c.chunk_no, exp_c.text, exp_c.start_offset, exp_c.end_offset
                    ):
                        pack_ok = False
                        break
                    pack_rows.append((cid, cid, doc.title, exp_c.text))
                if not pack_ok:
                    break
            if pack_ok:
                rows_to_insert.extend(pack_rows)
    else:
        active_packs = conn.execute(
            """
            SELECT p.id, p.publisher_id, p.collection_id, p.version, p.key_id,
                   p.title, p.access, p.issued_at, p.expires_at, p.payload_digest, p.envelope
            FROM collections AS col
            JOIN packs AS p ON p.id = col.current_pack_id
                           AND p.publisher_id = col.publisher_id
                           AND p.collection_id = col.collection_id
                           AND p.version = col.highest_version
            WHERE NOT EXISTS (
                SELECT 1 FROM packs AS newer
                WHERE newer.publisher_id = col.publisher_id
                  AND newer.collection_id = col.collection_id
                  AND newer.version > col.highest_version
            )
            ORDER BY p.id;
            """
        ).fetchall()

        for pack_row in active_packs:
            (
                pack_id, pub_id, col_id, version, key_id,
                pack_title, access, issued_at, expires_at, payload_digest, envelope_blob,
            ) = pack_row

            exp_dt = _parse_utc_instant(expires_at)
            iss_dt = _parse_utc_instant(issued_at)
            if exp_dt is None or iss_dt is None or current_now >= exp_dt or iss_dt >= exp_dt:
                continue

            signed_payload = _extract_signed_payload_unverified(bytes(envelope_blob), payload_digest)
            if signed_payload is None:
                continue
            if (
                signed_payload.get("publisher_id") != pub_id
                or signed_payload.get("collection_id") != col_id
                or signed_payload.get("version") != version
                or signed_payload.get("key_id") != key_id
                or signed_payload.get("title") != pack_title
                or signed_payload.get("access") != access
                or signed_payload.get("issued_at") != issued_at
                or signed_payload.get("expires_at") != expires_at
            ):
                continue

            signed_docs = signed_payload.get("documents")
            if not isinstance(signed_docs, list):
                continue

            db_docs = conn.execute(
                """
                SELECT id, doc_id, title, source_name, source_url, source_section, text, sha256
                FROM documents
                WHERE pack_id = ?
                ORDER BY id;
                """,
                (pack_id,),
            ).fetchall()
            if len(db_docs) != len(signed_docs):
                continue

            pack_rows = []
            pack_ok = True
            for db_doc, sdoc in zip(db_docs, signed_docs):
                doc_id_pk, d_id, d_title, d_sname, d_surl, d_ssec, d_text, d_sha = db_doc
                if not isinstance(sdoc, dict):
                    pack_ok = False
                    break
                if (d_id, d_title, d_sname, d_surl, d_ssec, d_text, d_sha) != (
                    sdoc.get("doc_id"), sdoc.get("title"), sdoc.get("source_name"),
                    sdoc.get("source_url"), sdoc.get("source_section"),
                    sdoc.get("text"), sdoc.get("sha256"),
                ):
                    pack_ok = False
                    break
                if hashlib.sha256(d_text.encode("utf-8")).hexdigest() != d_sha:
                    pack_ok = False
                    break
                expected_chunks = chunk_text(d_text)
                db_chunks = conn.execute(
                    """
                    SELECT id, chunk_no, text, start_offset, end_offset
                    FROM chunks
                    WHERE document_id = ?
                    ORDER BY chunk_no;
                    """,
                    (doc_id_pk,),
                ).fetchall()
                if len(db_chunks) != len(expected_chunks):
                    pack_ok = False
                    break
                for db_c, exp_c in zip(db_chunks, expected_chunks):
                    cid, cno, ctext, cstart, cend = db_c
                    if (cno, ctext, cstart, cend) != (
                        exp_c.chunk_no, exp_c.text, exp_c.start_offset, exp_c.end_offset
                    ):
                        pack_ok = False
                        break
                    pack_rows.append((cid, cid, str(sdoc["title"]), exp_c.text))
                if not pack_ok:
                    break
            if pack_ok:
                rows_to_insert.extend(pack_rows)

    if rows_to_insert:
        conn.executemany(
            "INSERT INTO chunks_fts(rowid, chunk_id, title, text) VALUES (?, ?, ?, ?);",
            rows_to_insert,
        )

    actual_fts = conn.execute(
        "SELECT rowid, chunk_id, title, text FROM chunks_fts ORDER BY rowid;"
    ).fetchall()
    expected_sorted = sorted(rows_to_insert, key=lambda r: r[0])
    if actual_fts != expected_sorted:
        raise sqlite3.DatabaseError("chunks_fts postcondition verification failed")
    return len(actual_fts)


def _sanitize_audit_text(value: str, max_len: int) -> str:
    cleaned = "".join(ch for ch in value if unicodedata.category(ch) != "Cc")
    return cleaned[:max_len]


def format_policy_ids(policy_ids: Sequence[str] | str | None) -> str | None:
    """Validate, deduplicate, and sort Cedar policy IDs for audit storage."""
    if policy_ids is None:
        return None
    raw_items = [policy_ids] if isinstance(policy_ids, str) else list(policy_ids)
    if not raw_items:
        return None
    unique: set[str] = set()
    for item in raw_items:
        if type(item) is not str:
            raise ValueError("Policy identifier must be a string")
        candidate = item.strip()
        if not _POLICY_ID_RE.fullmatch(candidate):
            raise ValueError(f"Invalid Cedar policy identifier: {candidate!r}")
        unique.add(candidate)
    joined = ",".join(sorted(unique))
    if len(joined) > 128:
        raise ValueError("Combined policy identifiers exceed audit field bound")
    return joined


def record_audit_event(
    conn: sqlite3.Connection,
    *,
    occurred_at: str,
    user_id: str | None,
    action: str,
    outcome: str,
    reason_code: str,
    pack_ref: str | None,
    policy_id: Sequence[str] | str | None,
    request_id: str,
    safe_detail: str,
) -> int:
    """Insert one non-sensitive audit row inside an active write transaction."""
    formatted_policy = format_policy_ids(policy_id)
    cur = conn.execute(
        """
        INSERT INTO audit_events(
            occurred_at, user_id, action, outcome, reason_code,
            pack_ref, policy_id, request_id, safe_detail
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
        """,
        (
            occurred_at,
            user_id,
            action,
            outcome,
            reason_code,
            pack_ref,
            formatted_policy,
            request_id,
            _sanitize_audit_text(safe_detail, 200),
        ),
    )
    assert cur.lastrowid is not None
    return int(cur.lastrowid)

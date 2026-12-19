"""SQLite storage, schema migrations, transactions, and FTS5 maintenance (Developer B).

All database writes—including pack activation, chunk persistence, FTS5 indexing,
session invalidation, and audit logging—live here. Retrieval (Developer A)
only receives short-lived read snapshots.
"""

from __future__ import annotations

import hashlib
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
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK;")
        raise


@contextmanager
def read_snapshot(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Open a consistent read snapshot (``BEGIN DEFERRED``) and always end it."""
    conn.execute("BEGIN DEFERRED;")
    try:
        yield conn
    finally:
        if conn.in_transaction:
            conn.execute("ROLLBACK;")


def _validate_schema(conn: sqlite3.Connection) -> None:
    existing = {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type IN ('table', 'view');"
        ).fetchall()
    }
    if not existing:
        return
    uv = conn.execute("PRAGMA user_version;").fetchone()
    if not uv or (uv[0] != 0 and uv[0] != SCHEMA_USER_VERSION):
        raise sqlite3.DatabaseError("Incompatible database schema version")
    for table, expected_cols in _EXPECTED_TABLES.items():
        if table not in existing:
            if uv[0] != 0:
                raise sqlite3.DatabaseError(f"Missing required table: {table}")
            continue
        cols = {row[1] for row in conn.execute(f"PRAGMA table_info({table});").fetchall()}
        if not expected_cols.issubset(cols):
            raise sqlite3.DatabaseError(f"Incompatible columns in table: {table}")


def init_db(db_path: Path, *, invalidate_sessions: bool = True) -> None:
    """Create schema if absent, verify compatibility, and close the owned connection."""
    with closing(connect(db_path)) as conn:
        _validate_schema(conn)
        conn.executescript(_SCHEMA_SQL)
        _validate_schema(conn)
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


def rebuild_fts_from_active(
    conn: sqlite3.Connection,
    *,
    registry: dict[str, Any] | None = None,
    now: datetime | None = None,
) -> int:
    """Rebuild ``chunks_fts`` solely from verified active, consistent, eligible content.

    Caller owns the ``write_tx(conn)``. Returns the number of indexed chunks.
    """
    conn.execute("DELETE FROM chunks_fts;")
    current_now = now if now is not None else datetime.now(timezone.utc)

    active_packs = conn.execute(
        """
        SELECT p.id, p.publisher_id, p.collection_id, p.version, p.key_id,
               p.access, p.issued_at, p.expires_at, p.payload_digest, p.envelope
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

    indexed = 0
    for pack_row in active_packs:
        (
            pack_id, pub_id, col_id, version, key_id,
            access, issued_at, expires_at, payload_digest, envelope_blob,
        ) = pack_row

        exp_dt = _parse_utc_instant(expires_at)
        iss_dt = _parse_utc_instant(issued_at)
        if exp_dt is None or iss_dt is None or current_now >= exp_dt or iss_dt >= exp_dt:
            continue

        if registry is not None:
            from backend.app.services.trust import (
                TrustVerificationError,
                _new_checks,
                _verify_envelope_and_payload,
            )

            try:
                _env, _pbytes, payload, computed_digest = _verify_envelope_and_payload(
                    bytes(envelope_blob), registry, now=current_now, checks=_new_checks()
                )
            except TrustVerificationError:
                continue
            if (
                computed_digest != payload_digest
                or payload.publisher_id != pub_id
                or payload.collection_id != col_id
                or payload.version != version
                or payload.key_id != key_id
                or payload.access != access
            ):
                continue

        docs = conn.execute(
            "SELECT id, title, text, sha256 FROM documents WHERE pack_id = ? ORDER BY id;",
            (pack_id,),
        ).fetchall()

        pack_rows_to_insert: list[tuple[int, int, str, str]] = []
        pack_ok = True
        for doc_id, title, text, sha256 in docs:
            if hashlib.sha256(text.encode("utf-8")).hexdigest() != sha256:
                pack_ok = False
                break
            expected_chunks = chunk_text(text)
            db_chunks = conn.execute(
                """
                SELECT id, chunk_no, text, start_offset, end_offset
                FROM chunks
                WHERE document_id = ?
                ORDER BY chunk_no;
                """,
                (doc_id,),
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
                pack_rows_to_insert.append((cid, cid, title, exp_c.text))
            if not pack_ok:
                break

        if pack_ok and pack_rows_to_insert:
            conn.executemany(
                "INSERT INTO chunks_fts(rowid, chunk_id, title, text) VALUES (?, ?, ?, ?);",
                pack_rows_to_insert,
            )
            indexed += len(pack_rows_to_insert)

    return indexed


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

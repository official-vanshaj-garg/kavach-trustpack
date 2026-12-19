"""SQLite storage, schema migrations, transactions, and FTS5 maintenance (Developer B).

All database writes—including pack activation, chunk persistence, FTS5 indexing,
session invalidation, and audit logging—live here. Retrieval (Developer A)
only receives short-lived read snapshots.
"""

from __future__ import annotations

import sqlite3
import unicodedata
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('reader', 'reviewer')),
    enabled INTEGER NOT NULL CHECK (enabled IN (0, 1))
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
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
    """Protect a write unit with ``BEGIN IMMEDIATE`` and atomic rollback."""
    conn.execute("BEGIN IMMEDIATE;")
    try:
        yield conn
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK;")
        raise
    else:
        conn.execute("COMMIT;")


@contextmanager
def read_snapshot(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Open a consistent read snapshot (``BEGIN DEFERRED``) and always end it."""
    conn.execute("BEGIN DEFERRED;")
    try:
        yield conn
    finally:
        if conn.in_transaction:
            conn.execute("ROLLBACK;")


def init_db(db_path: Path, *, invalidate_sessions: bool = True) -> None:
    """Create schema if absent and optionally invalidate all sessions on startup."""
    with connect(db_path) as conn:
        conn.executescript(_SCHEMA_SQL)
        if invalidate_sessions:
            with write_tx(conn):
                conn.execute("DELETE FROM sessions;")


def delete_expired_sessions(conn: sqlite3.Connection, now_iso: str) -> int:
    """Delete expired sessions; caller owns the write transaction."""
    cur = conn.execute("DELETE FROM sessions WHERE expires_at <= ?;", (now_iso,))
    return cur.rowcount


def rebuild_fts_from_active(conn: sqlite3.Connection) -> int:
    """Rebuild ``chunks_fts`` solely from current active collections.

    Caller owns the ``write_tx(conn)``. Returns the number of indexed chunks.
    """
    conn.execute("DELETE FROM chunks_fts;")
    cur = conn.execute(
        """
        INSERT INTO chunks_fts(rowid, chunk_id, title, text)
        SELECT c.id, c.id, d.title, c.text
        FROM collections AS col
        JOIN packs AS p ON p.id = col.current_pack_id
                       AND p.publisher_id = col.publisher_id
                       AND p.collection_id = col.collection_id
                       AND p.version = col.highest_version
        JOIN documents AS d ON d.pack_id = p.id
        JOIN chunks AS c ON c.document_id = d.id
        WHERE NOT EXISTS (
            SELECT 1 FROM packs AS newer
            WHERE newer.publisher_id = col.publisher_id
              AND newer.collection_id = col.collection_id
              AND newer.version > col.highest_version
        )
        ORDER BY c.id;
        """
    )
    return cur.rowcount


def _sanitize_audit_text(value: str, max_len: int) -> str:
    cleaned = "".join(ch for ch in value if unicodedata.category(ch) != "Cc")
    return cleaned[:max_len]


def format_policy_ids(policy_ids: Sequence[str] | str | None) -> str | None:
    """Format Cedar policy IDs into a deterministic, bounded audit string."""
    if policy_ids is None:
        return None
    if isinstance(policy_ids, str):
        cleaned = _sanitize_audit_text(policy_ids.strip(), 128)
        return cleaned or None
    unique: list[str] = []
    for pid in policy_ids:
        cleaned = _sanitize_audit_text(str(pid).strip(), 64)
        if cleaned and cleaned not in unique:
            unique.append(cleaned)
    if not unique:
        return None
    return ",".join(unique)[:128]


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

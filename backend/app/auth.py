"""Local authentication, session lifecycle, CSRF, and Host/Origin checks (Developer B)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import sqlite3
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from backend.app.db import delete_expired_sessions, utc_now_iso, write_tx

SESSION_COOKIE_NAME = "kavach_session"
ALLOWED_HOST = "127.0.0.1:8000"
ALLOWED_ORIGIN = "http://127.0.0.1:8000"

_PH = PasswordHasher()
_DUMMY_HASH = _PH.hash("kavach-dummy-constant-time-placeholder")
_SECRET_LOCK = threading.Lock()
_PROCESS_SECRET = secrets.token_bytes(32)


def get_process_secret() -> bytes:
    with _SECRET_LOCK:
        return _PROCESS_SECRET


def rotate_process_secret() -> bytes:
    """Rotate the in-memory CSRF HMAC key (must be paired with session invalidation)."""
    global _PROCESS_SECRET
    with _SECRET_LOCK:
        _PROCESS_SECRET = secrets.token_bytes(32)
        return _PROCESS_SECRET


class AuthError(Exception):
    """Fail-closed authentication, rate-limit, or request-protection error."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


@dataclass(frozen=True)
class AuthenticatedUser:
    id: str
    role: Literal["reader", "reviewer"]
    token_hash: str
    csrf_hash: str


@dataclass(frozen=True)
class LoginResult:
    user_id: str
    role: Literal["reader", "reviewer"]
    session_token: str
    csrf_token: str


class LoginRateLimiter:
    """Per-account failed login limiter (default: 5 failures per 60 seconds)."""

    def __init__(self, *, max_attempts: int = 5, window_seconds: float = 60.0) -> None:
        self._max_attempts = max_attempts
        self._window = window_seconds
        self._failures: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, dq: deque[float], now_mono: float) -> None:
        cutoff = now_mono - self._window
        while dq and dq[0] <= cutoff:
            dq.popleft()

    def is_limited(self, username: str, *, now_mono: float | None = None) -> bool:
        t = now_mono if now_mono is not None else time.monotonic()
        with self._lock:
            dq = self._failures[username]
            self._prune(dq, t)
            return len(dq) >= self._max_attempts

    def record_failure(self, username: str, *, now_mono: float | None = None) -> None:
        t = now_mono if now_mono is not None else time.monotonic()
        with self._lock:
            dq = self._failures[username]
            self._prune(dq, t)
            dq.append(t)

    def clear(self, username: str) -> None:
        with self._lock:
            self._failures.pop(username, None)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def derive_csrf_token(session_token: str, *, secret: bytes | None = None) -> str:
    key = secret if secret is not None else get_process_secret()
    mac = hmac.new(key, session_token.encode("ascii"), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).rstrip(b"=").decode("ascii")


def _parse_utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def check_request_origin(
    *,
    method: str,
    host: str | None,
    origin: str | None,
    allowed_host: str = ALLOWED_HOST,
    allowed_origin: str = ALLOWED_ORIGIN,
) -> None:
    """Enforce exact Host on all requests and exact Origin on mutations (and GET if present)."""
    if host != allowed_host:
        raise AuthError(403, "REQUEST_REJECTED", "Invalid Host header.")
    if method.upper() in ("POST", "PUT", "PATCH", "DELETE"):
        if origin != allowed_origin:
            raise AuthError(403, "REQUEST_REJECTED", "Invalid Origin header.")
    elif origin is not None and origin != allowed_origin:
        raise AuthError(403, "REQUEST_REJECTED", "Invalid Origin header.")


def authenticate_and_create_session(
    conn: sqlite3.Connection,
    *,
    username: str,
    password: str,
    session_minutes: int,
    rate_limiter: LoginRateLimiter,
    now: datetime | None = None,
    now_mono: float | None = None,
) -> LoginResult:
    """Verify credentials with Argon2id, rotate session, and derive CSRF token."""
    if not username or not password:
        raise AuthError(401, "INVALID_CREDENTIALS", "Invalid username or password.")

    if rate_limiter.is_limited(username, now_mono=now_mono):
        raise AuthError(429, "RATE_LIMITED", "Too many failed login attempts. Try again later.")

    row = conn.execute(
        "SELECT id, password_hash, role, enabled FROM users WHERE username = ?;",
        (username,),
    ).fetchone()

    if row is None:
        try:
            _PH.verify(_DUMMY_HASH, password)
        except VerifyMismatchError:
            pass
        rate_limiter.record_failure(username, now_mono=now_mono)
        raise AuthError(401, "INVALID_CREDENTIALS", "Invalid username or password.")

    user_id, password_hash, role, enabled = row
    try:
        _PH.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        rate_limiter.record_failure(username, now_mono=now_mono)
        raise AuthError(401, "INVALID_CREDENTIALS", "Invalid username or password.")

    if enabled != 1 or role not in ("reader", "reviewer"):
        rate_limiter.record_failure(username, now_mono=now_mono)
        raise AuthError(401, "INVALID_CREDENTIALS", "Invalid username or password.")

    rate_limiter.clear(username)
    current_now = now if now is not None else datetime.now(timezone.utc)
    now_iso = utc_now_iso(current_now)
    expires_iso = utc_now_iso(current_now + timedelta(minutes=session_minutes))

    session_token = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode("ascii")
    token_digest = hash_token(session_token)
    csrf_token = derive_csrf_token(session_token)
    csrf_digest = hash_token(csrf_token)

    with write_tx(conn):
        delete_expired_sessions(conn, now_iso)
        conn.execute("DELETE FROM sessions WHERE user_id = ?;", (user_id,))
        conn.execute(
            """
            INSERT INTO sessions(token_hash, user_id, expires_at, csrf_hash)
            VALUES (?, ?, ?, ?);
            """,
            (token_digest, user_id, expires_iso, csrf_digest),
        )

    return LoginResult(
        user_id=user_id,
        role=role,
        session_token=session_token,
        csrf_token=csrf_token,
    )


def validate_session(
    conn: sqlite3.Connection,
    session_token: str | None,
    *,
    now: datetime | None = None,
) -> AuthenticatedUser:
    """Resolve an active, unexpired session and enabled user from the DB."""
    if not session_token:
        raise AuthError(401, "AUTH_REQUIRED", "Authentication required.")
    try:
        token_digest = hash_token(session_token)
    except UnicodeEncodeError as exc:
        raise AuthError(401, "AUTH_REQUIRED", "Authentication required.") from exc

    row = conn.execute(
        """
        SELECT u.id, u.role, s.expires_at, s.csrf_hash, u.enabled
        FROM sessions AS s
        JOIN users AS u ON u.id = s.user_id
        WHERE s.token_hash = ?;
        """,
        (token_digest,),
    ).fetchone()

    if row is None:
        raise AuthError(401, "AUTH_REQUIRED", "Authentication required.")

    user_id, role, expires_at, csrf_hash, enabled = row
    current_now = now if now is not None else datetime.now(timezone.utc)
    if enabled != 1 or role not in ("reader", "reviewer") or current_now >= _parse_utc(expires_at):
        raise AuthError(401, "AUTH_REQUIRED", "Authentication required.")

    return AuthenticatedUser(
        id=user_id,
        role=role,
        token_hash=token_digest,
        csrf_hash=csrf_hash,
    )


def get_me_csrf(
    conn: sqlite3.Connection,
    session_token: str | None,
    *,
    now: datetime | None = None,
) -> tuple[AuthenticatedUser, str]:
    """Validate session and deterministically regenerate its CSRF token."""
    user = validate_session(conn, session_token, now=now)
    assert session_token is not None
    csrf_token = derive_csrf_token(session_token)
    if not hmac.compare_digest(hash_token(csrf_token), user.csrf_hash):
        raise AuthError(401, "AUTH_REQUIRED", "Authentication required.")
    return user, csrf_token


def verify_csrf_header(user: AuthenticatedUser, csrf_header: str | None) -> None:
    """Verify X-CSRF-Token against the session's stored csrf_hash in constant time."""
    if not csrf_header:
        raise AuthError(403, "REQUEST_REJECTED", "Missing CSRF token.")
    try:
        presented_digest = hash_token(csrf_header)
    except UnicodeEncodeError as exc:
        raise AuthError(403, "REQUEST_REJECTED", "Invalid CSRF token.") from exc
    if not hmac.compare_digest(presented_digest, user.csrf_hash):
        raise AuthError(403, "REQUEST_REJECTED", "Invalid CSRF token.")


def logout_session(conn: sqlite3.Connection, session_token: str | None) -> None:
    """Invalidate the presented session token if valid ASCII."""
    if not session_token:
        return
    try:
        token_digest = hash_token(session_token)
    except UnicodeEncodeError:
        return
    with write_tx(conn):
        conn.execute("DELETE FROM sessions WHERE token_hash = ?;", (token_digest,))

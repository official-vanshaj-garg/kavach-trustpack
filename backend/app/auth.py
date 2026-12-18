"""Standalone local identity service. Authorization remains with Cedar.

Use one long-lived AuthService in the single backend process. At startup and
on process-key rotation, invalidate_all_sessions() must succeed before serving.
The database layer supplies fresh connections and configures WAL where supported.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Literal

from argon2 import PasswordHasher, extract_parameters
from argon2.exceptions import HashingError, InvalidHashError, VerificationError
from argon2.profiles import RFC_9106_LOW_MEMORY

from .config import Settings

_HASHER = PasswordHasher.from_parameters(RFC_9106_LOW_MEMORY)
_PROCESS_KEY = secrets.token_bytes(32)
# Unpadded base64url of 32 bytes, including the two zero padding bits.
_TOKEN = re.compile(r"[A-Za-z0-9_-]{42}[AEIMQUYcgkosw048]")
_DIGEST = re.compile(r"[0-9a-f]{64}")
_UTC_TEXT = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z", re.ASCII)
_USERNAME_BYTES = 256
_PASSWORD_BYTES = 1024


class AuthError(Exception):
    """Safe service errors. Map codes at the HTTP boundary."""

    code = "INTERNAL_ERROR"

    def __init__(self) -> None:
        super().__init__(self.code)


class InvalidCredentials(AuthError):
    code = "INVALID_CREDENTIALS"


class InvalidSession(AuthError):
    code = "AUTH_REQUIRED"


class InvalidCSRF(AuthError):
    code = "REQUEST_REJECTED"


class RateLimited(AuthError):
    code = "RATE_LIMITED"


class StorageError(AuthError):
    code = "STORAGE_ERROR"


@dataclass(frozen=True, slots=True)
class AuthenticatedUser:
    id: str
    role: Literal["reader", "reviewer"]


@dataclass(frozen=True, slots=True)
class SessionInfo:
    user: AuthenticatedUser
    csrf_token: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class LoginResult:
    """Only info belongs in the response body. Set the cookie separately."""

    info: SessionInfo
    session_token: str = field(repr=False)
    expires_at: datetime


def _bounded(value: str, limit: int) -> bool:
    if type(value) is not str or not 0 < len(value) <= limit:
        return False
    try:
        return len(value.encode("utf-8")) <= limit
    except UnicodeEncodeError:
        return False


def hash_password(password: str) -> str:
    """Hash the exact password for local account provisioning."""
    if not _bounded(password, _PASSWORD_BYTES):
        raise InvalidCredentials()
    try:
        return _HASHER.hash(password)
    except HashingError:
        raise AuthError() from None


def verify_password(password: str, password_hash: str) -> bool:
    """Accept only the local Argon2id profile, bounding work even on corrupt data."""
    if not _bounded(password, _PASSWORD_BYTES) or not _bounded(password_hash, 256):
        return False
    try:
        if "\0" in password_hash or extract_parameters(password_hash) != RFC_9106_LOW_MEMORY:
            return False
        return _HASHER.verify(password_hash, password)
    except (InvalidHashError, VerificationError):
        return False


@dataclass
class _Attempts:
    failures: list[float] = field(default_factory=list)
    pending: int = 0


class _Throttle:
    """Rolling failure window. Reserve before verification, including unknown names."""

    _CAPACITY = 1024
    _LIMIT = 5

    def __init__(self, monotonic: Callable[[], float]) -> None:
        self._clock = monotonic
        self._lock = threading.Lock()
        self._accounts: dict[str, _Attempts] = {}
        self._pending = 0

    @contextmanager
    def attempt(self, username: str) -> Iterator[None]:
        with self._lock:
            cutoff = self._clock() - 60
            for name, state in list(self._accounts.items()):
                state.failures = [t for t in state.failures if t > cutoff]
                if not state.failures and not state.pending:
                    del self._accounts[name]
            # Bound simultaneous Argon2 memory use even across distinct names.
            if self._pending >= self._LIMIT:
                raise RateLimited()
            if username not in self._accounts and len(self._accounts) >= self._CAPACITY:
                raise RateLimited()
            state = self._accounts.setdefault(username, _Attempts())
            if len(state.failures) + state.pending >= self._LIMIT:
                raise RateLimited()
            state.pending += 1
            self._pending += 1

        try:
            yield
        except InvalidCredentials:
            with self._lock:
                state.failures.append(self._clock())
            raise
        else:
            with self._lock:
                state.failures.clear()
        finally:
            with self._lock:
                state.pending -= 1
                self._pending -= 1


def _valid_token(token: str) -> bool:
    return type(token) is str and _TOKEN.fullmatch(token) is not None


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def _csrf(token: str) -> str:
    # P4 uses a dedicated process-only key and the exact ASCII cookie value.
    mac = hmac.digest(_PROCESS_KEY, token.encode("ascii"), "sha256")
    return base64.urlsafe_b64encode(mac).rstrip(b"=").decode("ascii")


def _active(expiry: str, now: datetime) -> bool:
    if type(expiry) is not str or not _UTC_TEXT.fullmatch(expiry):
        return False
    try:
        return now < datetime.fromisoformat(expiry)
    except ValueError:
        return False


def _identity(user_id: str, role: str, enabled: int) -> AuthenticatedUser | None:
    if type(user_id) is not str or not user_id or role not in ("reader", "reviewer"):
        return None
    if type(enabled) is not int or enabled != 1:
        return None
    return AuthenticatedUser(user_id, role)


def _account(conn: sqlite3.Connection, username: str) -> tuple | None:
    # Match the throttle's exact, case-sensitive username key.
    row = conn.execute(
        "SELECT id, role, enabled, password_hash FROM users WHERE username = ? COLLATE BINARY",
        (username,),
    ).fetchone()
    return tuple(row) if row is not None else None


def _delete_session(conn: sqlite3.Connection, token: str) -> bool:
    key = (_digest(token),)
    count = conn.execute("DELETE FROM sessions WHERE token_hash = ?", key).rowcount
    if conn.execute("SELECT 1 FROM sessions WHERE token_hash = ?", key).fetchone():
        raise StorageError()
    return count == 1


def _cleanup(conn: sqlite3.Connection, now: datetime) -> int:
    rows = conn.execute("SELECT token_hash, expires_at FROM sessions")
    expired = [(key,) for key, expiry in rows if not _active(expiry, now)]
    count = conn.executemany("DELETE FROM sessions WHERE token_hash = ?", expired).rowcount
    if count != len(expired):
        raise StorageError()
    return count


def _issue(
    conn: sqlite3.Connection, user: AuthenticatedUser, expires: datetime, previous: str | None
) -> LoginResult:
    # Insert first so a collision cannot replace even the old session.
    expiry = expires.isoformat().replace("+00:00", "Z")
    for _ in range(3):
        token = secrets.token_urlsafe(32)
        if token == previous:
            continue
        csrf = _csrf(token)
        inserted = conn.execute(
            "INSERT INTO sessions(token_hash, user_id, expires_at, csrf_hash) "
            "VALUES (?, ?, ?, ?) ON CONFLICT(token_hash) DO NOTHING",
            (_digest(token), user.id, expiry, _digest(csrf)),
        )
        if inserted.rowcount == 1:
            return LoginResult(SessionInfo(user, csrf), token, expires)
    raise AuthError()


def _utc_now() -> datetime:
    return datetime.now(UTC)


class AuthService:
    def __init__(
        self,
        connect: Callable[[], sqlite3.Connection],
        settings: Settings,
        *,
        clock: Callable[[], datetime] = _utc_now,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._connect = connect
        self._duration = timedelta(minutes=settings.session_minutes)
        self._clock = clock
        self._throttle = _Throttle(monotonic)
        self._dummy_hash = hash_password(secrets.token_urlsafe(32))

    def _now(self) -> datetime:
        now = self._clock()
        if now.utcoffset() is None:
            raise AuthError()
        return now.astimezone(UTC)

    @contextmanager
    def _connection(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        try:
            with closing(self._connect()) as conn:
                conn.execute("PRAGMA busy_timeout = 5000")
                conn.execute("PRAGMA foreign_keys = ON")
                foreign_keys = conn.execute("PRAGMA foreign_keys").fetchone()
                if conn.in_transaction or not foreign_keys or foreign_keys[0] != 1:
                    raise StorageError()
                if write:
                    conn.execute("BEGIN IMMEDIATE")
                try:
                    yield conn
                    if write:
                        conn.execute("COMMIT")
                finally:
                    if write and conn.in_transaction:
                        conn.execute("ROLLBACK")
        except (sqlite3.Error, OSError):
            raise StorageError() from None

    def login(
        self, username: str, password: str, *, previous_token: str | None = None
    ) -> LoginResult:
        """Authenticate and rotate only the supplied prior cookie in one transaction."""
        if not _bounded(username, _USERNAME_BYTES) or not _bounded(password, _PASSWORD_BYTES):
            raise InvalidCredentials()
        with self._throttle.attempt(username):
            with self._connection() as conn:
                account = _account(conn, username)
            # No connection or write lock held during Argon2.
            verified = verify_password(password, account[3] if account else self._dummy_hash)
            if not verified or account is None:
                raise InvalidCredentials()
            user = _identity(*account[:3])
            if user is None:
                raise InvalidCredentials()

            with self._connection(write=True) as conn:
                if _account(conn, username) != account:
                    raise InvalidCredentials()
                now = self._now()
                result = _issue(conn, user, now + self._duration, previous_token)
                if previous_token is not None and _valid_token(previous_token):
                    _delete_session(conn, previous_token)
                _cleanup(conn, now)
            return result

    def resolve(self, token: str) -> SessionInfo:
        """Resolve current account state and regenerate the session's CSRF token."""
        if not _valid_token(token):
            raise InvalidSession()
        with self._connection() as conn:
            row = conn.execute(
                "SELECT u.id, u.role, u.enabled, s.expires_at, s.csrf_hash "
                "FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token_hash = ?",
                (_digest(token),),
            ).fetchone()
        if row is None:
            raise InvalidSession()
        user_id, role, enabled, expiry, stored = row
        user = _identity(user_id, role, enabled)
        if user is None or not _active(expiry, self._now()):
            raise InvalidSession()
        csrf = _csrf(token)
        if type(stored) is not str or not _DIGEST.fullmatch(stored):
            raise InvalidSession()
        if not hmac.compare_digest(_digest(csrf), stored):
            raise InvalidSession()
        return SessionInfo(user, csrf)

    def validate_csrf(self, token: str, csrf_token: str) -> AuthenticatedUser:
        info = self.resolve(token)
        if not _valid_token(csrf_token) or not hmac.compare_digest(
            _digest(csrf_token), _digest(info.csrf_token)
        ):
            raise InvalidCSRF()
        return info.user

    def revoke(self, token: str) -> bool:
        """Return False for a well-formed token already absent from storage."""
        if not _valid_token(token):
            raise InvalidSession()
        with self._connection(write=True) as conn:
            return _delete_session(conn, token)

    def cleanup_expired(self) -> int:
        """Remove expired or malformed expiry records independently of access checks."""
        with self._connection(write=True) as conn:
            return _cleanup(conn, self._now())

    def invalidate_all_sessions(self) -> int:
        """Mandatory startup barrier for P4. Propagate failures to block readiness."""
        with self._connection(write=True) as conn:
            count = conn.execute("DELETE FROM sessions").rowcount
            if conn.execute("SELECT 1 FROM sessions LIMIT 1").fetchone():
                raise StorageError()
            return count

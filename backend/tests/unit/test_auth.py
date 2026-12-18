"""Standalone identity tests. No HTTP, migrations, Cedar or demo accounts."""

import base64
import hashlib
import hmac
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta

import pytest
from argon2 import extract_parameters
from argon2.exceptions import HashingError, VerificationError
from argon2.profiles import RFC_9106_LOW_MEMORY

from backend.app import auth
from backend.app.config import Settings

_SCHEMA = """
CREATE TABLE users (
    id TEXT PRIMARY KEY NOT NULL,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('reader','reviewer')),
    enabled INTEGER NOT NULL CHECK(enabled IN (0,1))
);
CREATE TABLE sessions (
    token_hash TEXT PRIMARY KEY NOT NULL,
    user_id TEXT NOT NULL REFERENCES users(id),
    expires_at TEXT NOT NULL,
    csrf_hash TEXT NOT NULL
);
"""
# Synthetic input with decomposed Unicode, spaces and SQL punctuation.
_PASSWORD = "  e\u0301' OR 1=1 -- 🧊  "


def digest(value):
    return hashlib.sha256(value.encode("ascii")).hexdigest()


@dataclass
class Clock:
    now: datetime = datetime(2026, 12, 18, 10, 30, 0, 123456, tzinfo=UTC)
    ticks: float = 0


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture(scope="module")
def password_hash():
    return auth.hash_password(_PASSWORD)


@pytest.fixture
def connect(tmp_path, password_hash):
    path = tmp_path / "auth.sqlite3"

    def factory():
        conn = sqlite3.connect(path, isolation_level=None)
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    with closing(factory()) as conn:
        conn.executescript(_SCHEMA)
        conn.executemany(
            "INSERT INTO users VALUES (?, ?, ?, ?, ?)",
            [
                ("r-1", "Reader", password_hash, "reader", 1),
                ("v-1", "Reviewer", password_hash, "reviewer", 1),
                ("d-1", "Disabled", password_hash, "reader", 0),
            ],
        )
    return factory


@pytest.fixture
def db(connect):
    with closing(connect()) as conn:
        yield conn


@pytest.fixture
def service_factory(connect, clock):
    def create(factory=connect, minutes=60):
        settings = Settings(_env_file=None, KAVACH_SESSION_MINUTES=minutes)
        return auth.AuthService(factory, settings, clock=lambda: clock.now, monotonic=lambda: clock.ticks)

    return create


@pytest.fixture
def service(service_factory):
    return service_factory()


@pytest.fixture
def session(service):
    return service.login("Reader", _PASSWORD)


def test_argon2id_profile_salts_and_exact_password(password_hash):
    other = auth.hash_password(_PASSWORD)
    assert other != password_hash
    assert other.startswith("$argon2id$v=19$m=65536,t=3,p=4$")
    assert extract_parameters(other) == RFC_9106_LOW_MEMORY
    assert auth.verify_password(_PASSWORD, other)
    assert not auth.verify_password(_PASSWORD.strip(), other)
    assert not auth.verify_password(_PASSWORD.replace("e\u0301", "é"), other)
    assert not auth.verify_password(_PASSWORD, password_hash.replace("65536", "999999999"))
    assert not auth.verify_password(_PASSWORD, password_hash.replace("argon2id", "argon2i"))
    assert not auth.verify_password(_PASSWORD, password_hash + "\0")
    assert not auth.verify_password(_PASSWORD, b"bad")


def test_verification_exception_fails_closed(service, db, monkeypatch):
    def error(*args):
        raise VerificationError("internal details")

    monkeypatch.setattr(type(auth._HASHER), "verify", error)
    with pytest.raises(auth.InvalidCredentials, match="^INVALID_CREDENTIALS$"):
        service.login("Reader", _PASSWORD)
    assert db.execute("SELECT * FROM sessions").fetchall() == []


def test_hash_failure_has_no_sensitive_diagnostics(monkeypatch):
    def error(*args):
        raise HashingError("internal details")

    monkeypatch.setattr(type(auth._HASHER), "hash", error)
    with pytest.raises(auth.AuthError, match="^INTERNAL_ERROR$"):
        auth.hash_password(_PASSWORD)


@pytest.mark.parametrize("bad", [None, 123, b"abc", "", "\ud800", "x" * 1025, "é" * 513])
def test_reject_bad_credentials(service, bad, password_hash):
    with pytest.raises(auth.InvalidCredentials):
        auth.hash_password(bad)
    assert not auth.verify_password(bad, password_hash)
    with pytest.raises(auth.InvalidCredentials):
        service.login("Reader", bad)
    with pytest.raises(auth.InvalidCredentials):
        service.login(bad, _PASSWORD)


def test_credential_byte_boundaries(service, db):
    username = "é" * 128
    password = "é" * 512
    db.execute("UPDATE users SET username=?, password_hash=? WHERE id='r-1'",
               (username, auth.hash_password(password)))
    assert service.login(username, password).info.user.id == "r-1"
    with pytest.raises(auth.InvalidCredentials):
        service.login(username + "a", password)


def test_generic_failures_and_bound_sql(service, db):
    outcomes = set()
    for username, password in [
        ("Reader", "wrong"),
        ("reader", _PASSWORD),
        ("Disabled", _PASSWORD),
        ("Unknown", _PASSWORD),
        ("' OR 1=1 --", _PASSWORD),
    ]:
        with pytest.raises(auth.InvalidCredentials) as caught:
            service.login(username, password)
        outcomes.add(str(caught.value))
    db.execute("UPDATE users SET password_hash='broken' WHERE id='r-1'")
    with pytest.raises(auth.InvalidCredentials) as caught:
        service.login("Reader", _PASSWORD)
    assert outcomes == {str(caught.value)} == {"INVALID_CREDENTIALS"}
    assert db.execute("SELECT * FROM sessions").fetchall() == []
    db.execute("UPDATE users SET username=? WHERE id='v-1'", ("' OR 1=1 --",))
    assert service.login("' OR 1=1 --", _PASSWORD).info.user.id == "v-1"


def test_session_storage_and_p4_derivation(service_factory, db, clock, caplog, password_hash):
    caplog.set_level("DEBUG")
    service = service_factory(minutes=7)
    result = service.login("Reviewer", _PASSWORD)
    token, csrf = result.session_token, result.info.csrf_token
    assert asdict(result.info) == {"user": {"id": "v-1", "role": "reviewer"}, "csrf_token": csrf}
    assert len(base64.urlsafe_b64decode(token + "=")) == 32
    expected = hmac.digest(auth._PROCESS_KEY, token.encode("ascii"), "sha256")
    assert csrf == base64.urlsafe_b64encode(expected).rstrip(b"=").decode("ascii")
    assert token != csrf
    assert result.expires_at == clock.now + timedelta(minutes=7)
    assert db.execute("SELECT * FROM sessions").fetchall() == [
        (digest(token), "v-1", "2026-12-18T10:37:00.123456Z", digest(csrf))
    ]
    dump = "\n".join(db.iterdump())
    for raw in (token, csrf, _PASSWORD):
        assert raw not in dump
    with pytest.raises(auth.InvalidCredentials) as failure:
        service.login("Reviewer", "synthetic-wrong", previous_token=token)
    with pytest.raises(auth.InvalidCSRF) as rejected:
        service.validate_csrf(token, token)
    visible = caplog.text + repr((result, failure.value, rejected.value))
    for secret in (token, csrf, password_hash, _PASSWORD, "synthetic-wrong", digest(token), digest(csrf)):
        assert secret not in visible


def test_same_process_persistence_and_startup_barrier(service_factory, session, monkeypatch, db):
    other = service_factory()
    assert other.resolve(session.session_token) == session.info
    other.login("Reviewer", _PASSWORD)
    monkeypatch.setattr(auth, "_PROCESS_KEY", auth.secrets.token_bytes(32))
    with pytest.raises(auth.InvalidSession):
        other.resolve(session.session_token)
    assert other.invalidate_all_sessions() == 2
    assert db.execute("SELECT count(*) FROM sessions").fetchone()[0] == 0
    assert other.invalidate_all_sessions() == 0
    fresh = other.login("Reader", _PASSWORD)
    assert other.resolve(fresh.session_token) == fresh.info


def test_read_live_account_identity_only(service, db, session):
    token = session.session_token
    assert service.resolve(token).user == auth.AuthenticatedUser("r-1", "reader")
    with pytest.raises(TypeError):
        service.login("Reader", _PASSWORD, role="reviewer")
    db.execute("UPDATE users SET role='reviewer' WHERE id='r-1'")
    assert service.resolve(token).user.role == "reviewer"
    db.execute("UPDATE users SET role='reader' WHERE id='r-1'")
    assert service.validate_csrf(token, session.info.csrf_token).role == "reader"
    db.execute("UPDATE users SET enabled=0 WHERE id='r-1'")
    with pytest.raises(auth.InvalidSession):
        service.resolve(token)
    db.execute("PRAGMA foreign_keys=OFF")  # Simulate orphaned data in a damaged database.
    db.execute("DELETE FROM users WHERE id='r-1'")
    with pytest.raises(auth.InvalidSession):
        service.resolve(token)


def test_invalid_stored_role(service, db, session):
    db.execute("PRAGMA ignore_check_constraints = ON")
    db.execute("UPDATE users SET role='admin' WHERE id='r-1'")
    with pytest.raises(auth.InvalidCredentials):
        service.login("Reader", _PASSWORD)
    with pytest.raises(auth.InvalidSession):
        service.resolve(session.session_token)


@pytest.mark.parametrize("bad", [None, 1, b"token", "", "a" * 42, "A" * 42 + "B", "é" * 43, "A" * 10000])
def test_malformed_cookie_and_csrf(service, session, bad):
    with pytest.raises(auth.InvalidSession):
        service.resolve(bad)
    with pytest.raises(auth.InvalidSession):
        service.revoke(bad)
    with pytest.raises(auth.InvalidCSRF):
        service.validate_csrf(session.session_token, bad)


def test_absolute_expiry_and_manual_cleanup(service, session, clock, db):
    assert session.expires_at == clock.now + timedelta(hours=1)
    clock.now = session.expires_at - timedelta(microseconds=1)
    assert service.resolve(session.session_token) == session.info
    live = service.login("Reviewer", _PASSWORD)
    clock.now += timedelta(microseconds=1)
    with pytest.raises(auth.InvalidSession):
        service.validate_csrf(session.session_token, session.info.csrf_token)
    assert db.execute("SELECT count(*) FROM sessions").fetchone()[0] == 2
    assert service.cleanup_expired() == 1
    assert service.cleanup_expired() == 0
    assert service.resolve(live.session_token) == live.info


def test_login_cleans_expired_sessions(service, session, clock, db):
    clock.now = session.expires_at + timedelta(seconds=1)
    service.login("Reader", _PASSWORD)
    assert db.execute("SELECT token_hash FROM sessions WHERE token_hash=?",
                      (digest(session.session_token),)).fetchone() is None


def test_malformed_expiry_rejected(service, session, db):
    for invalid in ("", "2099-12-30", "2099-12-30T10:00:00", "2099-12-30T10:00:00+01:00",
                    "2099-02-29T10:00:00Z", "2099-01-01T25:00:00Z", b"corrupt"):
        db.execute("UPDATE sessions SET expires_at=?", (invalid,))
        with pytest.raises(auth.InvalidSession):
            service.resolve(session.session_token)
    assert service.cleanup_expired() == 1


def test_unknown_token_rotation_revocation_and_csrf_binding(service, session, db):
    old = session.session_token
    csrf = session.info.csrf_token
    unrelated = service.login("Reader", _PASSWORD)
    with pytest.raises(auth.InvalidSession):
        service.resolve("A" * 43)
    with pytest.raises(auth.InvalidCredentials):
        service.login("Reader", "wrong", previous_token=old)
    assert service.resolve(old) == session.info
    assert db.execute("SELECT count(*) FROM sessions").fetchone() == (2,)
    assert service.validate_csrf(old, csrf) == session.info.user
    altered = ("B" if csrf[0] == "A" else "A") + csrf[1:]
    for bad in (altered, unrelated.info.csrf_token):
        with pytest.raises(auth.InvalidCSRF):
            service.validate_csrf(old, bad)
    fresh = service.login("Reader", _PASSWORD, previous_token=old)
    assert len({fresh.session_token, old, unrelated.session_token}) == 3
    with pytest.raises(auth.InvalidSession):
        service.validate_csrf(old, csrf)
    with pytest.raises(auth.InvalidCSRF):
        service.validate_csrf(fresh.session_token, csrf)
    assert service.revoke(fresh.session_token)
    assert not service.revoke(fresh.session_token)
    with pytest.raises(auth.InvalidSession):
        service.validate_csrf(fresh.session_token, fresh.info.csrf_token)
    assert service.resolve(unrelated.session_token) == unrelated.info


def test_corrupt_csrf_digest_denies_even_if_supplied_value_matches(service, session, db):
    supplied = "A" * 43
    for invalid in ("bad", "é" * 64, b"broken", digest(supplied)):
        db.execute("UPDATE sessions SET csrf_hash=?", (invalid,))
        with pytest.raises(auth.InvalidSession):
            service.resolve(session.session_token)
        with pytest.raises(auth.InvalidSession):
            service.validate_csrf(session.session_token, supplied)


def test_collision_never_replaces_session(service, session, db, monkeypatch):
    old = session.session_token
    new = auth.secrets.token_urlsafe(32)
    values = iter([old, new])
    monkeypatch.setattr(auth.secrets, "token_urlsafe", lambda size: next(values))
    assert service.login("Reviewer", _PASSWORD).session_token == new
    assert service.resolve(old) == session.info
    monkeypatch.setattr(auth.secrets, "token_urlsafe", lambda size: old)
    with pytest.raises(auth.AuthError, match="INTERNAL_ERROR"):
        service.login("Reader", _PASSWORD, previous_token=new)
    with pytest.raises(auth.AuthError, match="INTERNAL_ERROR"):
        service.login("Reader", _PASSWORD, previous_token=old)
    assert db.execute("SELECT count(*) FROM sessions").fetchone() == (2,)
    assert service.resolve(old) == session.info
    assert service.resolve(new).user.id == "v-1"


def fail_attempts(service, username, count):
    for _ in range(count):
        with pytest.raises(auth.InvalidCredentials):
            service.login(username, "wrong")


def test_rolling_throttle_independent_accounts_and_clock(service, clock):
    fail_attempts(service, "Reader", 1)
    clock.ticks = 30
    fail_attempts(service, "Reader", 4)
    clock.now += timedelta(days=2)  # Wall clock cannot shorten the throttle.
    clock.ticks = 59.999
    with pytest.raises(auth.RateLimited):
        service.login("Reader", _PASSWORD)
    fail_attempts(service, "reader", 1)
    assert service.login("Reviewer", _PASSWORD).info.user.id == "v-1"
    clock.ticks = 60
    fail_attempts(service, "Reader", 1)
    with pytest.raises(auth.RateLimited):
        service.login("Reader", _PASSWORD)
    clock.ticks = 90
    assert service.login("Reader", _PASSWORD).info.user.id == "r-1"


def test_committed_success_resets_failures(service):
    fail_attempts(service, "Reader", 4)
    service.login("Reader", _PASSWORD)
    fail_attempts(service, "Reader", 5)
    with pytest.raises(auth.RateLimited):
        service.login("Reader", _PASSWORD)


def test_unknown_names_and_saturation_do_not_evict_live_limits(service, clock, monkeypatch):
    monkeypatch.setattr(auth._Throttle, "_CAPACITY", 2)
    fail_attempts(service, "Reader", 5)
    fail_attempts(service, "unknown", 5)
    for name in [f"other{i}" for i in range(20)] + ["unknown", "Reader"]:
        with pytest.raises(auth.RateLimited):
            service.login(name, _PASSWORD)
    assert len(service._throttle._accounts) == 2
    clock.ticks = 60
    assert service.login("Reviewer", _PASSWORD).info.user.id == "v-1"


def test_pending_verification_reserves_last_slot(service, db, clock, monkeypatch):
    fail_attempts(service, "Reader", 4)
    started, resume = threading.Event(), threading.Event()
    verify = auth.verify_password

    def blocked(password, encoded):
        if password == "wrong":
            started.set()
            assert resume.wait(10)
        return verify(password, encoded)

    monkeypatch.setattr(auth, "verify_password", blocked)
    with ThreadPoolExecutor(max_workers=1) as pool:
        fifth = pool.submit(service.login, "Reader", "wrong")
        try:
            assert started.wait(10)
            with pytest.raises(auth.RateLimited):
                service.login("Reader", _PASSWORD)
            # Expiring prior failures cannot discard pending work.
            clock.ticks = 61
            for _ in range(4):
                with pytest.raises(auth.InvalidCredentials):
                    service.login("Reader", "different")
            with pytest.raises(auth.RateLimited):
                service.login("Reader", _PASSWORD)
        finally:
            resume.set()
        with pytest.raises(auth.InvalidCredentials):
            fifth.result()
    with pytest.raises(auth.RateLimited):
        service.login("Reader", _PASSWORD)
    assert db.execute("SELECT * FROM sessions").fetchall() == []


def test_global_reservations_bound_unknown_name_work(service, monkeypatch):
    started, resume = threading.Event(), threading.Event()
    original = auth.verify_password
    monkeypatch.setattr(auth._Throttle, "_LIMIT", 1)

    def observe(password, encoded):
        if password == "wrong":
            assert encoded == service._dummy_hash
            started.set()
            assert resume.wait(10)
        return original(password, encoded)

    monkeypatch.setattr(auth, "verify_password", observe)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(service.login, "unknown", "wrong")
        try:
            assert started.wait(10)
            with pytest.raises(auth.RateLimited):
                service.login("Reviewer", _PASSWORD)
        finally:
            resume.set()
        with pytest.raises(auth.InvalidCredentials):
            pending.result()
    assert service.login("Reviewer", _PASSWORD).info.user.role == "reviewer"


@pytest.mark.parametrize("change", [
    "UPDATE users SET enabled=0 WHERE id='r-1'",
    "UPDATE users SET password_hash='changed' WHERE id='r-1'",
    "UPDATE users SET role='reviewer' WHERE id='r-1'",
    "DELETE FROM users WHERE id='r-1'",
])
def test_account_rechecked_after_real_verification_without_write_lock(service, db, monkeypatch, change):
    original = auth.verify_password
    db.execute("PRAGMA busy_timeout=0")

    def verify_and_change(password, encoded):
        assert original(password, encoded)
        db.execute(change)
        return True

    monkeypatch.setattr(auth, "verify_password", verify_and_change)
    with pytest.raises(auth.InvalidCredentials):
        service.login("Reader", _PASSWORD)
    assert db.execute("SELECT * FROM sessions").fetchall() == []


def test_connection_failure_and_missing_tables_fail_closed(service_factory, db, service):
    def unavailable():
        raise sqlite3.OperationalError("private database path")

    failed = service_factory(unavailable)
    with pytest.raises(auth.StorageError, match="^STORAGE_ERROR$") as error:
        failed.login("Reader", _PASSWORD)
    assert error.value.__suppress_context__
    with pytest.raises(auth.StorageError):
        failed.invalidate_all_sessions()
    db.execute("DROP TABLE sessions")
    db.execute("DROP TABLE users")
    with pytest.raises(auth.StorageError):
        service.login("Reader", _PASSWORD)
    with pytest.raises(auth.StorageError):
        service.resolve("A" * 43)


def test_factory_must_supply_fresh_connection(service_factory, connect):
    def already_started():
        conn = connect()
        conn.execute("BEGIN")
        return conn

    with pytest.raises(auth.StorageError):
        service_factory(already_started).login("Reader", _PASSWORD)


def test_delete_failure_rolls_back_rotation_revocation_and_startup(service, session, db, caplog):
    before = db.execute("SELECT * FROM sessions").fetchall()
    db.execute("""
        CREATE TRIGGER stop_delete BEFORE DELETE ON sessions
        BEGIN SELECT RAISE(ABORT, 'sensitive storage details'); END
    """)
    with pytest.raises(auth.StorageError, match="^STORAGE_ERROR$"):
        service.login("Reader", _PASSWORD, previous_token=session.session_token)
    with pytest.raises(auth.StorageError):
        service.revoke(session.session_token)
    with pytest.raises(auth.StorageError):
        service.invalidate_all_sessions()
    assert db.execute("SELECT * FROM sessions").fetchall() == before
    assert service.resolve(session.session_token) == session.info
    assert "sensitive storage details" not in caplog.text


def test_commit_failure_cannot_issue_token_or_reset_throttle(service_factory, db, session):
    # Start with FK checks explicitly off. The service must enable them.
    path = db.execute("PRAGMA database_list").fetchone()[2]
    commits = []

    def unchecked():
        conn = sqlite3.connect(path)
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.execute("PRAGMA defer_foreign_keys=ON")
        conn.set_trace_callback(lambda statement: commits.append(True) if statement == "COMMIT" else None)
        return conn

    service = service_factory(unchecked)
    fail_attempts(service, "Reader", 4)
    before = db.execute("SELECT * FROM sessions").fetchall()
    db.executescript("""
        CREATE TRIGGER fail_commit AFTER INSERT ON sessions
        BEGIN UPDATE sessions SET user_id='missing' WHERE token_hash=NEW.token_hash; END;
    """)
    with pytest.raises(auth.StorageError, match="^STORAGE_ERROR$"):
        service.login("Reader", _PASSWORD, previous_token=session.session_token)
    assert commits == [True]
    assert db.execute("SELECT * FROM sessions").fetchall() == before
    assert service.resolve(session.session_token) == session.info
    fail_attempts(service, "Reader", 1)
    with pytest.raises(auth.RateLimited):
        service.login("Reader", _PASSWORD)


def test_naive_clock_rejected_without_session(service, clock, db):
    clock.now = clock.now.replace(tzinfo=None)
    with pytest.raises(auth.AuthError, match="INTERNAL_ERROR"):
        service.login("Reader", _PASSWORD)
    assert db.execute("SELECT * FROM sessions").fetchall() == []


def test_silently_skipped_delete_blocks_rotation_and_startup(service, session, db, clock):
    db.execute("""
        CREATE TRIGGER skip_delete BEFORE DELETE ON sessions
        BEGIN SELECT RAISE(IGNORE); END
    """)
    before = db.execute("SELECT * FROM sessions").fetchall()
    with pytest.raises(auth.StorageError):
        service.login("Reader", _PASSWORD, previous_token=session.session_token)
    with pytest.raises(auth.StorageError):
        service.revoke(session.session_token)
    with pytest.raises(auth.StorageError):
        service.invalidate_all_sessions()
    clock.now = session.expires_at
    with pytest.raises(auth.StorageError):
        service.cleanup_expired()
    assert db.execute("SELECT * FROM sessions").fetchall() == before

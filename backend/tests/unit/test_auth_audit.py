"""Unit and storage tests for auth, sessions, CSRF, Host/Origin, and audit pagination."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from backend.app.auth import (
    AuthError,
    LoginRateLimiter,
    authenticate_and_create_session,
    check_request_origin,
    get_me_csrf,
    logout_session,
    rotate_process_secret,
    validate_session,
    verify_csrf_header,
)
from backend.app.db import connect, init_db, record_audit_event, utc_now_iso, write_tx
from backend.app.services.audit import list_audit_events
from scripts.init_demo import upsert_demo_users

NOW = datetime(2026, 12, 18, 12, 0, 0, tzinfo=timezone.utc)


def _setup_users(tmp_path):
    db_path = tmp_path / "auth.sqlite3"
    init_db(db_path)
    upsert_demo_users(db_path, reader_password="reader-pass-123", reviewer_password="reviewer-pass-123")
    return db_path


def test_login_rotation_expiry_logout_and_csrf(tmp_path):
    db_path = _setup_users(tmp_path)
    limiter = LoginRateLimiter()

    with connect(db_path) as conn:
        first = authenticate_and_create_session(
            conn, username="demo-reader", password="reader-pass-123",
            session_minutes=60, rate_limiter=limiter, now=NOW, now_mono=100.0,
        )
        assert first.user_id == "reader-01"
        assert first.role == "reader"

        # /auth/me regenerates identical CSRF token
        user, me_csrf = get_me_csrf(conn, first.session_token, now=NOW)
        assert me_csrf == first.csrf_token
        verify_csrf_header(user, me_csrf)

        with pytest.raises(AuthError) as bad_csrf:
            verify_csrf_header(user, "wrong-csrf")
        assert bad_csrf.value.status_code == 403
        assert bad_csrf.value.code == "REQUEST_REJECTED"

        # Second login rotates token and invalidates first session
        second = authenticate_and_create_session(
            conn, username="demo-reader", password="reader-pass-123",
            session_minutes=60, rate_limiter=limiter, now=NOW, now_mono=101.0,
        )
        assert second.session_token != first.session_token
        with pytest.raises(AuthError):
            validate_session(conn, first.session_token, now=NOW)

        # Expiry at exact 60 minutes
        with pytest.raises(AuthError):
            validate_session(conn, second.session_token, now=NOW + timedelta(minutes=60))

        # Logout invalidates session
        logout_session(conn, second.session_token)
        with pytest.raises(AuthError):
            validate_session(conn, second.session_token, now=NOW)


def test_rate_limit_and_disabled_user(tmp_path):
    db_path = _setup_users(tmp_path)
    limiter = LoginRateLimiter(max_attempts=5, window_seconds=60.0)

    with connect(db_path) as conn:
        for i in range(5):
            with pytest.raises(AuthError) as exc:
                authenticate_and_create_session(
                    conn, username="demo-reader", password="wrong",
                    session_minutes=60, rate_limiter=limiter, now=NOW, now_mono=10.0 + i,
                )
            assert exc.value.status_code == 401
            assert exc.value.code == "INVALID_CREDENTIALS"

        with pytest.raises(AuthError) as limited:
            authenticate_and_create_session(
                conn, username="demo-reader", password="reader-pass-123",
                session_minutes=60, rate_limiter=limiter, now=NOW, now_mono=20.0,
            )
        assert limited.value.status_code == 429
        assert limited.value.code == "RATE_LIMITED"

        # Window expires -> succeeds
        res = authenticate_and_create_session(
            conn, username="demo-reader", password="reader-pass-123",
            session_minutes=60, rate_limiter=limiter, now=NOW, now_mono=75.0,
        )
        assert res.user_id == "reader-01"

        # Disabled user cannot validate existing session
        with write_tx(conn):
            conn.execute("UPDATE users SET enabled = 0 WHERE id = 'reader-01';")
        with pytest.raises(AuthError):
            validate_session(conn, res.session_token, now=NOW)


def test_startup_invalidation_and_secret_rotation(tmp_path):
    db_path = _setup_users(tmp_path)
    limiter = LoginRateLimiter()

    with connect(db_path) as conn:
        login = authenticate_and_create_session(
            conn, username="demo-reviewer", password="reviewer-pass-123",
            session_minutes=60, rate_limiter=limiter, now=NOW, now_mono=1.0,
        )
        rotate_process_secret()
        with pytest.raises(AuthError):
            get_me_csrf(conn, login.session_token, now=NOW)

    init_db(db_path, invalidate_sessions=True)
    with connect(db_path) as conn:
        with pytest.raises(AuthError):
            validate_session(conn, login.session_token, now=NOW)


def test_origin_and_host_checks():
    check_request_origin(method="GET", host="127.0.0.1:8000", origin=None)
    check_request_origin(method="POST", host="127.0.0.1:8000", origin="http://127.0.0.1:8000")

    for bad_host in (None, "localhost:8000", "evil.example:8000"):
        with pytest.raises(AuthError) as exc:
            check_request_origin(method="GET", host=bad_host, origin=None)
        assert exc.value.status_code == 403

    for bad_origin in (None, "null", "http://localhost:8000", "https://127.0.0.1:8000"):
        with pytest.raises(AuthError) as exc:
            check_request_origin(method="POST", host="127.0.0.1:8000", origin=bad_origin)
        assert exc.value.status_code == 403


def test_audit_cursor_pagination(tmp_path):
    db_path = tmp_path / "audit.sqlite3"
    init_db(db_path)
    with connect(db_path) as conn:
        with write_tx(conn):
            for i in range(1, 6):
                record_audit_event(
                    conn, occurred_at=utc_now_iso(NOW), user_id="reviewer-01",
                    action="ImportPack", outcome="accepted", reason_code="ACCEPTED",
                    pack_ref=f"pub:col:{i}", policy_id=None, request_id=f"r{i}",
                    safe_detail=f"Event {i}",
                )

        page1 = list_audit_events(conn, limit=2)
        assert [e.id for e in page1.events] == [5, 4]
        assert page1.next_cursor == 4

        page2 = list_audit_events(conn, limit=2, before_id=page1.next_cursor)
        assert [e.id for e in page2.events] == [3, 2]
        assert page2.next_cursor == 2

        page3 = list_audit_events(conn, limit=2, before_id=page2.next_cursor)
        assert [e.id for e in page3.events] == [1]
        assert page3.next_cursor is None

        with pytest.raises(ValueError):
            list_audit_events(conn, limit=101)
        with pytest.raises(ValueError):
            list_audit_events(conn, limit=10, before_id=0)

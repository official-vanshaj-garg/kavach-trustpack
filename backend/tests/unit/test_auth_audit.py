"""Audit pagination and DB-to-AuthService integration tests."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from backend.app.auth import AuthService, InvalidSession
from backend.app.config import Settings
from backend.app.db import connect, connection_factory, init_db, record_audit_event, utc_now_iso, write_tx
from backend.app.services.audit import format_policy_ids, list_audit_events
from scripts.init_demo import upsert_demo_users

NOW = datetime(2026, 12, 18, 12, 0, 0, tzinfo=timezone.utc)


def test_db_init_demo_users_and_auth_service_integration(tmp_path):
    """Verify db.connection_factory and init_demo.upsert_demo_users integrate with main's AuthService."""
    db_path = tmp_path / "integrated.sqlite3"
    init_db(db_path)
    upsert_demo_users(
        db_path,
        reader_password="reader-pass-123",
        reviewer_password="reviewer-pass-123",
    )

    settings = Settings(KAVACH_DB=db_path)
    auth = AuthService(connection_factory(db_path), settings, clock=lambda: NOW)

    login = auth.login("demo-reader", "reader-pass-123")
    assert login.info.user.id == "reader-01"
    assert login.info.user.role == "reader"

    resolved = auth.resolve(login.session_token)
    assert resolved.user == login.info.user
    assert resolved.csrf_token == login.info.csrf_token
    assert auth.validate_csrf(login.session_token, resolved.csrf_token) == login.info.user

    assert auth.invalidate_all_sessions() == 1
    with pytest.raises(InvalidSession):
        auth.resolve(login.session_token)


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
        with pytest.raises(ValueError):
            list_audit_events(conn, limit=10, before_id=2**63)


def test_format_policy_ids_coordination():
    assert format_policy_ids(None) is None
    assert format_policy_ids(()) is None
    assert format_policy_ids(("z", "a", "z")) == "a,z"
    assert format_policy_ids("  workspace-reviewer ") == "workspace-reviewer"
    with pytest.raises(ValueError):
        format_policy_ids(("bad,comma",))
    with pytest.raises(ValueError):
        format_policy_ids(("a" * 65,))
    with pytest.raises(ValueError):
        format_policy_ids(("a" * 64, "b" * 64, "c" * 64))

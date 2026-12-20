"""Audit log read queries with cursor pagination (Developer B)."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from backend.app.db import format_policy_ids

__all__ = ["AuditEvent", "AuditPage", "format_policy_ids", "list_audit_events"]


@dataclass(frozen=True)
class AuditEvent:
    id: int
    occurred_at: str
    user_id: str | None
    action: str
    outcome: str
    reason_code: str
    pack_ref: str | None
    policy_id: str | None
    request_id: str
    safe_detail: str


@dataclass(frozen=True)
class AuditPage:
    events: list[AuditEvent]
    next_cursor: int | None


def list_audit_events(
    conn: sqlite3.Connection,
    *,
    limit: int = 50,
    before_id: int | None = None,
) -> AuditPage:
    """Return audit events in descending ID order with exclusive cursor pagination."""
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("limit must be an integer between 1 and 100")
    if before_id is not None and (type(before_id) is not int or not 1 <= before_id <= 9_223_372_036_854_775_807):
        raise ValueError("before_id must be a positive 64-bit integer")

    if before_id is None:
        rows = conn.execute(
            """
            SELECT id, occurred_at, user_id, action, outcome, reason_code,
                   pack_ref, policy_id, request_id, safe_detail
            FROM audit_events
            ORDER BY id DESC
            LIMIT ?;
            """,
            (limit + 1,),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT id, occurred_at, user_id, action, outcome, reason_code,
                   pack_ref, policy_id, request_id, safe_detail
            FROM audit_events
            WHERE id < ?
            ORDER BY id DESC
            LIMIT ?;
            """,
            (before_id, limit + 1),
        ).fetchall()

    has_more = len(rows) > limit
    page_rows = rows[:limit]
    events = [
        AuditEvent(
            id=int(r[0]),
            occurred_at=r[1],
            user_id=r[2],
            action=r[3],
            outcome=r[4],
            reason_code=r[5],
            pack_ref=r[6],
            policy_id=r[7],
            request_id=r[8],
            safe_detail=r[9],
        )
        for r in page_rows
    ]
    next_cursor = events[-1].id if has_more and events else None
    return AuditPage(events=events, next_cursor=next_cursor)

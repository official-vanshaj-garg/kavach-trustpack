"""Production runtime composition (I6-A). Built once per process at startup.

No connection is held here: every request opens and closes its own short-lived
SQLite connection. Startup fails closed: any storage, registry or Cedar problem
raises and the server never reports ready.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timezone

from . import db
from .auth import AuthService
from .config import Settings
from .services import trust
from .services.cedar import Action, CedarAuthorizer, CedarUser, CedarWorkspace


def utc_clock() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class Runtime:
    settings: Settings
    auth: AuthService
    authorizer: CedarAuthorizer
    connect: Callable
    clock: Callable[[], datetime] = utc_clock
    # Single inference admission slot (one model request in flight).
    inference: threading.Lock = field(default_factory=threading.Lock)


def prepare(settings: Settings, *, clock: Callable[[], datetime] = utc_clock) -> Runtime:
    """Initialise storage, sessions, Cedar and the verified FTS index, or raise."""
    db.init_db(settings.db_path, invalidate_sessions=False)
    connect = db.connection_factory(settings.db_path)
    auth = AuthService(connect, settings, clock=clock)
    # Sole P4 owner of startup invalidation: a restart always requires a new login.
    auth.invalidate_all_sessions()

    authorizer = CedarAuthorizer.from_settings(settings)
    authorizer.validate()
    # Known-decision smoke test: readiness requires a real ALLOW and a real DENY.
    allow = authorizer.authorize(CedarUser("startup-reviewer", "reviewer"), Action.IMPORT_PACK, CedarWorkspace())
    deny = authorizer.authorize(CedarUser("startup-reader", "reader"), Action.IMPORT_PACK, CedarWorkspace())
    if not allow.allowed or deny.allowed:
        raise RuntimeError("Cedar startup decisions did not match the policy.")

    registry = trust.load_trust_registry(settings.trust_registry_path)
    with closing(connect()) as conn, db.write_tx(conn):
        db.rebuild_fts_from_active(conn, registry=registry, now=clock())
    return Runtime(settings=settings, auth=auth, authorizer=authorizer, connect=connect, clock=clock)

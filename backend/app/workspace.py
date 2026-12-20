"""I6 protected workspace API: health, packs, import, documents, search, ask, audit.

Every protected route resolves the session (and CSRF for POST) through the
reviewed I5 dependencies, asks the real Cedar engine for each operation, and
only ever releases current, trust-verified, authorized content. Request bodies
are read manually after authorization so no framework body parsing can run
before the policy decision.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from . import api, auth, db
from .models import EvidenceIntegrityError
from .runtime import Runtime
from .services import trust
from .services.audit import list_audit_events
from .services.cedar import Action, CedarError, CedarPack, CedarUser, CedarWorkspace, Decision
from .services.local_ai import answer
from .services.retrieval import retrieve

router = APIRouter(prefix="/api/v1")

APP_NAME = "KAVACH TrustPack"
APP_VERSION = "0.1.0"
MULTIPART_CAP = 1_114_112  # P5: whole multipart body including framing.
JSON_CAP = 16 * 1024
_POSITIVE_ID = re.compile(r"[1-9][0-9]{0,17}")
_JSON_TYPE = re.compile(r'application/json(?:[ \t]*;[ \t]*charset=(?:utf-8|"utf-8"))?', re.I)
_MULTIPART_TYPE = re.compile(r"multipart/form-data;[ \t]*boundary=.+", re.I | re.S)
_IMPORT_CODES = {
    "MALFORMED_ENVELOPE", "PAYLOAD_TOO_LARGE", "UNKNOWN_KEY", "KEY_DISABLED", "BAD_SIGNATURE",
    "SCHEMA_INVALID", "KEY_SCOPE_MISMATCH", "HASH_MISMATCH", "FUTURE_ISSUE", "EXPIRED",
    "VERSION_ROLLBACK", "VERSION_CONFLICT", "STORAGE_ERROR",
}
_CHECK_STATES = {"passed", "failed", "not_evaluated"}


@dataclass(frozen=True)
class _AuditEvent:
    user_id: str
    action: Action
    outcome: str
    reason: str
    policy_ids: tuple[str, ...]
    detail: str


class AppError(Exception):
    """A fixed public error. Only allowlisted codes and messages reach the client."""

    def __init__(self, status: int, code: str, message: str, checks: dict | None = None) -> None:
        super().__init__(code)
        self.status, self.code, self.message, self.checks = status, code, message, checks
        self.audit: _AuditEvent | None = None


def _denied() -> AppError:
    return AppError(403, "POLICY_DENIED", "Access denied.")


def _not_found() -> AppError:
    return AppError(404, "NOT_FOUND", "Resource unavailable.")


def _cedar_error() -> AppError:
    return AppError(503, "CEDAR_ERROR", "Authorization engine unavailable.")


def _storage_error() -> AppError:
    return AppError(503, "STORAGE_ERROR", "Storage unavailable.")


def _invalid() -> AppError:
    return AppError(422, "INVALID_REQUEST", "Invalid request.")


async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    # A decision can fail inside a read snapshot or the activation transaction.
    # Write only after the owner's context has unwound. Never serialize this event.
    if exc.audit is not None:
        await run_in_threadpool(_audit, request.app.state.runtime, request, exc.audit)
    error: dict[str, Any] = {"code": exc.code, "message": exc.message}
    if exc.checks is not None:
        error["checks"] = exc.checks
    return JSONResponse({"request_id": request.state.request_id, "error": error}, status_code=exc.status)


def _ok(request: Request, data: dict, status: int = 200) -> JSONResponse:
    return JSONResponse({"request_id": request.state.request_id, "data": data}, status_code=status)


async def _runtime(request: Request) -> Runtime:
    runtime = getattr(request.app.state, "runtime", None)
    if runtime is None:
        raise auth.StorageError()
    return runtime


Rt = Annotated[Runtime, Depends(_runtime)]
Session = Annotated[auth.SessionInfo, Depends(api.current_session)]
Mutator = Annotated[auth.AuthenticatedUser, Depends(api.protected_mutation)]


# --- shared helpers ------------------------------------------------------------------


def _principal(user: auth.AuthenticatedUser) -> CedarUser:
    return CedarUser(user.id, user.role)


def _authorize(rt: Runtime, user: auth.AuthenticatedUser, action: Action, resource,
               *, filter_only: bool = False) -> Decision:
    try:
        decision = rt.authorizer.authorize(_principal(user), action, resource)
    except CedarError:
        error = _cedar_error()
        error.audit = _AuditEvent(user.id, action, "error", error.code, (), error.message)
        raise error from None
    # Filtering a global list is not a denial of the user's request.
    if not decision.allowed and not filter_only:
        error = _not_found() if isinstance(resource, CedarPack) else _denied()
        error.audit = _AuditEvent(user.id, action, "denied", "POLICY_DENIED",
                                  decision.policy_ids, "Authorization denied.")
        raise error
    return decision


def _audit(rt: Runtime, request: Request, event: _AuditEvent) -> None:
    """Best effort for rejected requests only. Acceptance stays in the import transaction."""
    try:
        with closing(rt.connect()) as conn, db.write_tx(conn):
            db.record_audit_event(
                conn, occurred_at=db.utc_now_iso(rt.clock()), user_id=event.user_id, action=event.action.value,
                outcome=event.outcome, reason_code=event.reason, pack_ref=None, policy_id=event.policy_ids,
                request_id=request.state.request_id, safe_detail=event.detail,
            )
    except (sqlite3.Error, ValueError, OSError):
        pass


def _registry(rt: Runtime) -> dict:
    try:
        return trust.load_trust_registry(rt.settings.trust_registry_path)
    except trust.TrustRegistryError:
        raise _storage_error() from None


def _current_records(rt: Runtime, conn: sqlite3.Connection, registry: dict) -> list:
    try:
        return trust.load_verified_current_packs(conn, registry, now=rt.clock())
    except sqlite3.Error:
        raise _storage_error() from None


def _cedar_pack(p) -> CedarPack:
    return CedarPack(p.publisher_id, p.collection_id, p.version, p.access, p.active, p.valid)


def _summary(p) -> dict:
    return {
        "id": p.pack_id, "title": p.title, "version": p.version, "access": p.access,
        "publisher": p.publisher_id, "issued_at": p.issued_at, "expires_at": p.expires_at,
        "doc_count": len(p.documents),
    }


async def _read_json(request: Request, allowed: set[str], text_field: str) -> tuple[str, int | None]:
    """Strict, bounded JSON body: {text_field: str 1-500, pack_id?: positive int}."""
    types = request.headers.getlist("content-type")
    lengths = request.headers.getlist("content-length")
    if len(types) != 1 or not _JSON_TYPE.fullmatch(types[0]) or "content-encoding" in request.headers:
        raise AppError(400, "INVALID_REQUEST", "Invalid request.")
    if lengths:
        if len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,20}", lengths[0]):
            raise AppError(400, "INVALID_REQUEST", "Invalid request.")
        if int(lengths[0]) > JSON_CAP:
            raise AppError(413, "PAYLOAD_TOO_LARGE", "Request too large.")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > JSON_CAP:
            raise AppError(413, "PAYLOAD_TOO_LARGE", "Request too large.")
        body.extend(chunk)
    if lengths and len(body) != int(lengths[0]):
        raise AppError(400, "INVALID_REQUEST", "Invalid request.")

    def unique(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError
            obj[key] = value
        return obj

    def no_constants(_):
        raise ValueError

    try:
        data = json.loads(body.decode("utf-8"), object_pairs_hook=unique, parse_constant=no_constants)
    except (ValueError, RecursionError):
        raise AppError(400, "INVALID_REQUEST", "Invalid request.") from None
    if not isinstance(data, dict) or text_field not in data or not set(data) <= allowed:
        raise _invalid()
    text = data[text_field]
    if type(text) is not str or not 1 <= len(text) <= 500 or text.isspace() or "\x00" in text:
        raise _invalid()
    pack_id = data.get("pack_id")
    if "pack_id" in data and (type(pack_id) is not int or not 1 <= pack_id <= 2**63 - 1):
        raise _invalid()
    return text, pack_id


# --- scope capture and fresh release (contracts §6 P6) --------------------------------


@dataclass(frozen=True)
class Scope:
    user_id: str
    role: str
    explicit: int | None
    packs: tuple
    docs: dict


def _acquire(rt: Runtime, request: Request, user: auth.AuthenticatedUser, explicit: int | None,
             query: str | None) -> tuple[Scope, list]:
    registry = _registry(rt)
    try:
        with closing(rt.connect()) as conn, db.read_snapshot(conn):
            records = _current_records(rt, conn, registry)
            selected = []
            for p in records:
                if explicit is not None and p.pack_id != explicit:
                    continue
                if not (p.active and p.valid):
                    continue
                if _authorize(
                    rt, user, Action.QUERY_PACK, _cedar_pack(p), filter_only=explicit is None
                ).allowed:
                    selected.append(p)
            if explicit is not None and not selected:
                raise _not_found()
            docs = [d for p in selected for d in p.documents]
            hits = retrieve(conn, query, docs) if (query is not None and docs) else []
    except (sqlite3.Error, EvidenceIntegrityError):
        raise _storage_error() from None
    scope = Scope(
        user_id=user.id, role=user.role, explicit=explicit,
        packs=tuple(sorted(
            (p.pack_id, p.publisher_id, p.collection_id, p.version, p.access, p.payload_digest,
             p.issued_at, p.expires_at) for p in selected
        )),
        docs={(d.pack_id, d.version, d.doc_id): (d.title, d.source_name, d.source_url, d.source_section, d.text)
              for p in selected for d in p.documents},
    )
    return scope, hits


def _release(rt: Runtime, request: Request, original: Scope, hits: list) -> None:
    """Reopen storage, recheck session, trust and Cedar for the original scope."""
    fresh_user = api.current_session(request, rt.auth).user  # 401 if gone/expired/disabled
    fresh, _ = _acquire(rt, request, fresh_user, original.explicit, None)  # 404 if explicit lost
    if (fresh.user_id, fresh.role, fresh.packs) != (original.user_id, original.role, original.packs):
        raise AppError(409, "RESULT_STALE", "Results changed. Please retry.")
    for hit in hits:
        doc = fresh.docs.get((hit.pack_id, hit.version, hit.doc_id))
        if doc is None or doc[:4] != (hit.title, hit.source_name, hit.source_url, hit.source_section):
            raise AppError(409, "RESULT_STALE", "Results changed. Please retry.")
        if doc[4][hit.start_offset:hit.end_offset] != hit.excerpt:
            raise _storage_error()


# --- routes --------------------------------------------------------------------------


@router.get("/health")
def health(request: Request, rt: Rt) -> JSONResponse:
    try:
        with closing(rt.connect()) as conn:
            conn.execute("SELECT 1 FROM sqlite_master LIMIT 1;").fetchall()
    except (sqlite3.Error, OSError):
        raise _storage_error() from None
    try:
        rt.authorizer.validate()
    except CedarError:
        raise _cedar_error() from None
    return _ok(request, {
        "app": APP_NAME, "db": True, "cedar_ready": True,
        # No operator flag enables inference, so the product runs source-only.
        "ai_ready": False, "model": rt.settings.model, "version": APP_VERSION,
    })


def _library_snapshot(rt: Runtime, wanted: int | None) -> list[trust.VerifiedPackRecord]:
    registry = _registry(rt)
    try:
        with closing(rt.connect()) as conn, db.read_snapshot(conn):
            records = _current_records(rt, conn, registry)
    except sqlite3.Error:
        raise _storage_error() from None
    return [p for p in records if p.active and p.valid and (wanted is None or p.pack_id == wanted)]


def _library_view(rt: Runtime, request: Request, user: auth.AuthenticatedUser,
                  wanted: int | None = None) -> list[trust.VerifiedPackRecord]:
    # A signed update may commit during ViewPack. Compare complete verified
    # records in a new snapshot, and authorize a changed view at most once more.
    for _ in range(2):
        if wanted is None:
            _authorize(rt, user, Action.LIST_PACKS, CedarWorkspace())
        records = _library_snapshot(rt, wanted)
        if wanted is not None and not records:
            raise _not_found()
        visible = [
            p for p in records
            if _authorize(rt, user, Action.VIEW_PACK, _cedar_pack(p), filter_only=wanted is None).allowed
        ]
        fresh_user = api.current_session(request, rt.auth).user
        if fresh_user.id != user.id:
            raise auth.InvalidSession()
        if fresh_user.role == user.role and records == _library_snapshot(rt, wanted):
            return visible
        user = fresh_user
    raise AppError(409, "RESULT_STALE", "Results changed. Please retry.")


@router.get("/packs")
def list_packs(request: Request, rt: Rt, session: Session) -> JSONResponse:
    visible = _library_view(rt, request, session.user)
    return _ok(request, {"packs": [_summary(p) for p in visible]})


@router.get("/packs/{pack_id}/documents")
def pack_documents(pack_id: str, request: Request, rt: Rt, session: Session) -> JSONResponse:
    if not _POSITIVE_ID.fullmatch(pack_id):
        raise _not_found()
    match, = _library_view(rt, request, session.user, int(pack_id))
    return _ok(request, {
        "pack_id": match.pack_id,
        "version": match.version,
        "documents": [
            {
                "doc_id": d.doc_id, "title": d.title, "source_name": d.source_name,
                "source_url": d.source_url, "source_section": d.source_section, "text": d.text,
                "sha256": hashlib.sha256(d.text.encode("utf-8")).hexdigest(),
            }
            for d in match.documents
        ],
    })


def _evidence(hit) -> dict:
    return hit.model_dump(mode="json")


@router.post("/search")
async def search(request: Request, rt: Rt, user: Mutator) -> JSONResponse:
    query, pack_id = await _read_json(request, {"query", "pack_id"}, "query")

    def run():
        scope, hits = _acquire(rt, request, user, pack_id, query)
        _release(rt, request, scope, hits)
        return hits

    hits = await run_in_threadpool(run)
    return _ok(request, {"hits": [_evidence(h) for h in hits]})


@router.post("/ask")
async def ask(request: Request, rt: Rt, user: Mutator) -> JSONResponse:
    question, pack_id = await _read_json(request, {"question", "pack_id"}, "question")

    def run():
        scope, hits = _acquire(rt, request, user, pack_id, question)
        # Only evidence can reach the model, so only then is the single slot required.
        if hits and not rt.inference.acquire(blocking=False):
            raise AppError(429, "AI_BUSY", "Another question is being answered. Try again shortly.")
        try:
            if hits:
                # Fresh pre-dispatch check; no transaction is held across answer().
                _release(rt, request, scope, hits)
            try:
                result = answer(question, hits, rt.settings)
            except EvidenceIntegrityError:
                raise _storage_error() from None
        finally:
            if hits:
                rt.inference.release()
        _release(rt, request, scope, list(result.citations))
        return result

    result = await run_in_threadpool(run)
    return _ok(request, {
        "mode": result.mode, "answer": result.answer,
        "citations": [_evidence(c) for c in result.citations],
        "model": result.model, "elapsed_ms": result.elapsed_ms,
    })


@router.get("/audit")
def audit(request: Request, rt: Rt, session: Session) -> JSONResponse:
    user = session.user
    _authorize(rt, user, Action.VIEW_AUDIT, CedarWorkspace())
    params = request.query_params.multi_items()
    keys = [k for k, _ in params]
    if len(keys) != len(set(keys)) or not set(keys) <= {"limit", "before_id"}:
        raise _invalid()
    values = dict(params)
    limit, before = 50, None
    if "limit" in values:
        if not re.fullmatch(r"[1-9][0-9]{0,2}", values["limit"]) or int(values["limit"]) > 100:
            raise _invalid()
        limit = int(values["limit"])
    if "before_id" in values:
        if not _POSITIVE_ID.fullmatch(values["before_id"]):
            raise _invalid()
        before = int(values["before_id"])
    try:
        with closing(rt.connect()) as conn, db.read_snapshot(conn):
            page = list_audit_events(conn, limit=limit, before_id=before)
    except ValueError:
        raise _invalid() from None
    except sqlite3.Error:
        raise _storage_error() from None
    _authorize(rt, api.current_session(request, rt.auth).user, Action.VIEW_AUDIT, CedarWorkspace())
    return _ok(request, {
        "events": [
            {
                "id": e.id, "occurred_at": e.occurred_at, "user_id": e.user_id, "action": e.action,
                "outcome": e.outcome, "reason_code": e.reason_code, "pack_ref": e.pack_ref,
                "policy_id": e.policy_id, "request_id": e.request_id, "safe_detail": e.safe_detail,
            }
            for e in page.events
        ],
        "next_cursor": page.next_cursor,
    })


def _declared_upload_length(request: Request) -> int | None:
    """Reject known transport overflow without reading the body or evaluating policy."""
    lengths = request.headers.getlist("content-length")
    if lengths:
        if len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,20}", lengths[0]):
            raise AppError(400, "MALFORMED_ENVELOPE", "Upload must be one multipart file field.")
        length = int(lengths[0])
        if length > MULTIPART_CAP:
            raise AppError(413, "PAYLOAD_TOO_LARGE", "Package exceeds the upload limit.")
        return length
    return None


async def _bounded_multipart(request: Request, max_file: int, declared: int | None) -> bytes:
    """Count actual bytes even with Content-Length, then parse one file field."""
    types = request.headers.getlist("content-type")
    if len(types) != 1 or not _MULTIPART_TYPE.fullmatch(types[0]) or "content-encoding" in request.headers:
        raise AppError(400, "MALFORMED_ENVELOPE", "Upload must be one multipart file field.")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MULTIPART_CAP:
            raise AppError(413, "PAYLOAD_TOO_LARGE", "Package exceeds the upload limit.")
        body.extend(chunk)
    if declared is not None and len(body) != declared:
        raise AppError(400, "MALFORMED_ENVELOPE", "Upload must be one multipart file field.")

    async def stream():
        yield bytes(body)

    form = None
    try:
        form = await MultiPartParser(request.headers, stream(), max_files=1, max_fields=1).parse()
        items = form.multi_items()
        if len(items) != 1 or items[0][0] != "file" or not isinstance(items[0][1], UploadFile):
            raise AppError(400, "MALFORMED_ENVELOPE", "Upload must be one multipart file field.")
        data = await items[0][1].read(max_file + 1)
    except MultiPartException:
        raise AppError(400, "MALFORMED_ENVELOPE", "Upload must be one multipart file field.") from None
    finally:
        if form is not None:
            await form.close()
    if len(data) > max_file:
        raise AppError(413, "PAYLOAD_TOO_LARGE", "Package exceeds the upload limit.")
    return data


@router.post("/packs/import")
async def import_pack(request: Request, rt: Rt, user: Mutator) -> JSONResponse:
    declared = _declared_upload_length(request)
    # ImportPack is decided before any byte of the body is read or parsed.
    decision = await run_in_threadpool(_authorize, rt, user, Action.IMPORT_PACK, CedarWorkspace())
    try:
        raw = await _bounded_multipart(request, min(rt.settings.max_upload_bytes, 1_048_576), declared)
    except AppError as exc:
        exc.audit = _AuditEvent(user.id, Action.IMPORT_PACK, "rejected", exc.code,
                                decision.policy_ids, "Upload rejected.")
        raise

    def run():
        def recheck():
            fresh = api.current_session(request, rt.auth).user
            if (fresh.id, fresh.role) != (user.id, user.role):
                raise auth.InvalidSession()
            _authorize(rt, fresh, Action.IMPORT_PACK, CedarWorkspace())

        registry = _registry(rt)
        try:
            with closing(rt.connect()) as conn:
                return trust.verify_and_import_pack(
                    conn, raw, registry, user_id=user.id, request_id=request.state.request_id,
                    policy_id=decision.policy_ids, revalidate_before_activate=recheck,
                    registry_path=rt.settings.trust_registry_path, clock=rt.clock,
                )
        except trust.TrustVerificationError as exc:
            code = exc.code if exc.code in _IMPORT_CODES else "STORAGE_ERROR"
            status = exc.status_code if exc.status_code in (400, 409, 413, 422, 503) else 503
            checks = {k: v for k, v in (exc.checks or {}).items()
                      if k in trust._CHECK_NAMES and v in _CHECK_STATES} or None
            message = trust._SAFE_AUDIT_DETAILS.get(code, "Package rejected.")
            raise AppError(status, code, message, checks) from None
        except sqlite3.Error:
            raise _storage_error() from None

    outcome = await run_in_threadpool(run)
    p = outcome.pack
    return _ok(request, {
        "pack": {
            "id": p.id, "title": p.title, "version": p.version, "access": p.access,
            "publisher": p.publisher, "issued_at": p.issued_at, "expires_at": p.expires_at,
            "doc_count": p.doc_count,
        },
        "reason": outcome.reason,
        "checks": dict(outcome.checks),
    }, status=outcome.status_code)

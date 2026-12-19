"""HTTP-only protections for the exact loopback release authority."""

import json
import re
import secrets

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from . import auth

_HOST = b"127.0.0.1:8000"
_ORIGIN = b"http://127.0.0.1:8000"
_LOGIN_BYTES = 16 * 1024
_JSON_TYPE = re.compile(rb'application/json(?:[ \t]*;[ \t]*charset=(?:utf-8|"utf-8"))?', re.I)

# Only fixed public strings cross the HTTP boundary.
_REJECTED = (403, "REQUEST_REJECTED", "Request rejected.")
_AUTH_ERRORS = {
    auth.InvalidCredentials: (401, "INVALID_CREDENTIALS", "Invalid credentials."),
    auth.InvalidSession: (401, "AUTH_REQUIRED", "Authentication required."),
    auth.InvalidCSRF: _REJECTED,
    auth.RateLimited: (429, "RATE_LIMITED", "Try again later."),
    auth.StorageError: (503, "STORAGE_ERROR", "Storage unavailable."),
}
_INTERNAL = (500, "INTERNAL_ERROR", "Internal error.")


def _error(request_id: str, status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        {"request_id": request_id, "error": {"code": code, "message": message}},
        status_code=status,
    )


async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    return _error(request.state.request_id, 422, "INVALID_REQUEST", "Invalid request.")


async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
    status = exc.status_code
    request_id = request.state.request_id
    if status == 404:
        return _error(request_id, 404, "NOT_FOUND", "Resource unavailable.")
    if status == 413:
        return _error(request_id, 413, "PAYLOAD_TOO_LARGE", "Request too large.")
    if status >= 500:
        return _error(request_id, *_INTERNAL)
    response = _error(request_id, status, "INVALID_REQUEST", "Invalid request.")
    if status == 405 and exc.headers and "Allow" in exc.headers:
        response.headers["Allow"] = exc.headers["Allow"]
    return response


def _allowed(scope: Scope) -> bool:
    hosts, origins = [], []
    for name, value in scope["headers"]:
        if name == b"host":
            hosts.append(value)
        elif name == b"origin":
            origins.append(value)
        elif name == b"forwarded" or name.startswith(b"x-forwarded-"):
            return False
    origin_optional = scope["method"] == "GET" and not origins
    return hosts == [_HOST] and (origin_optional or origins == [_ORIGIN])


class SecurityBoundary:
    """Check raw headers before routing. Wrap even rejected responses with metadata."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = secrets.token_hex(16)
        # Framework lookups expect lowercase names. Preserve every occurrence and
        # the exact bytes of each value, including conflicting Cookie/CSRF fields.
        scope = dict(scope, headers=[(key.lower(), value) for key, value in scope["headers"]])
        scope.setdefault("state", {})["request_id"] = request_id
        started = False

        async def send_response(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                headers["Cache-Control"] = "no-store"
                started = True
            await send(message)

        if not _allowed(scope):
            failure = _REJECTED
        else:
            try:
                await self.app(scope, receive, send_response)
                return
            except Exception as exc:
                # Never let unfiltered diagnostics reach the server's error logger.
                if started:
                    raise RuntimeError("Response interrupted.") from None
                failure = _AUTH_ERRORS.get(type(exc), _INTERNAL)
        await _error(request_id, *failure)(scope, receive, send_response)


def _unique_fields(pairs: list[tuple]) -> dict:
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError
        obj[key] = value
    return obj


def _reject_constant(value: str) -> None:
    raise ValueError


async def login_credentials(request: Request) -> tuple[str, str]:
    """Bound the stream before decoding. Never put credentials in validation errors."""
    types = request.headers.getlist("content-type")
    lengths = request.headers.getlist("content-length")
    if len(types) != 1 or not _JSON_TYPE.fullmatch(types[0].encode("latin-1")):
        raise HTTPException(400)
    if "content-encoding" in request.headers:
        raise HTTPException(400)
    if lengths:
        if (
            len(lengths) != 1
            or "transfer-encoding" in request.headers
            or not re.fullmatch(r"[0-9]{1,20}", lengths[0])
        ):
            raise HTTPException(400)
        if int(lengths[0]) > _LOGIN_BYTES:
            raise HTTPException(413)

    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > _LOGIN_BYTES:
            raise HTTPException(413)
        body.extend(chunk)
    if lengths and len(body) != int(lengths[0]):
        raise HTTPException(400)
    try:
        data = json.loads(
            body.decode("utf-8"), object_pairs_hook=_unique_fields, parse_constant=_reject_constant
        )
    except (ValueError, RecursionError):
        raise HTTPException(400) from None

    if not isinstance(data, dict) or data.keys() != {"username", "password"}:
        raise HTTPException(422)
    for name, limit in (("username", 256), ("password", 1024)):
        value = data[name]
        try:
            if not isinstance(value, str) or not 0 < len(value.encode("utf-8")) <= limit:
                raise HTTPException(422)
        except UnicodeEncodeError:
            raise HTTPException(422) from None
    return data["username"], data["password"]

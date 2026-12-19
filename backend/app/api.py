"""I5 routes. Session and CSRF dependencies do not grant resource access."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse

from . import auth
from .http_security import login_credentials

router = APIRouter(prefix="/api/v1")
_COOKIE = "kavach_session"


async def _service(request: Request) -> auth.AuthService:
    service = request.app.state.auth_service
    if service is None:
        raise auth.StorageError()
    return service


Service = Annotated[auth.AuthService, Depends(_service)]


def _cookie(request: Request) -> str | None:
    # Inspect every field before a cookie jar can collapse duplicate names.
    token = None
    for header in request.headers.getlist("cookie"):
        if "," in header:
            # Cookie pairs use semicolons. A comma-folded field can hide another token.
            raise auth.InvalidSession()
        for pair in header.split(";"):
            name, separator, value = pair.strip(" \t").partition("=")
            if name.strip(" \t") == _COOKIE:
                if token is not None or not separator or name != _COOKIE:
                    raise auth.InvalidSession()
                token = value
    return token


def current_session(request: Request, service: Service) -> auth.SessionInfo:
    return service.resolve(_cookie(request) or "")


def protected_mutation(request: Request, service: Service) -> auth.AuthenticatedUser:
    fields = request.headers.getlist("x-csrf-token")
    # AuthService checks the session first. An absent or ambiguous header cannot pass.
    return service.validate_csrf(_cookie(request) or "", fields[0] if len(fields) == 1 else "")


def _session_response(request: Request, info: auth.SessionInfo) -> JSONResponse:
    return JSONResponse({
        "request_id": request.state.request_id,
        "data": {
            "user": {"id": info.user.id, "role": info.user.role},
            "csrf_token": info.csrf_token,
        },
    })


@router.post("/auth/login")
def login(
    request: Request,
    service: Service,
    credentials: Annotated[tuple[str, str], Depends(login_credentials)],
) -> Response:
    result = service.login(*credentials, previous_token=_cookie(request))
    response = _session_response(request, result.info)
    response.set_cookie(
        _COOKIE, result.session_token, max_age=request.app.state.cookie_seconds,
        path="/api/v1", httponly=True, samesite="strict", secure=request.scope["scheme"] == "https",
    )
    return response


@router.get("/auth/me")
def me(request: Request, session: Annotated[auth.SessionInfo, Depends(current_session)]) -> Response:
    return _session_response(request, session)


@router.post("/auth/logout", dependencies=[Depends(protected_mutation)])
def logout(request: Request, service: Service) -> Response:
    if not service.revoke(_cookie(request) or ""):
        raise auth.InvalidSession()
    response = Response(status_code=204)
    response.delete_cookie(
        _COOKIE, path="/api/v1", httponly=True, samesite="strict",
        secure=request.scope["scheme"] == "https",
    )
    return response


@router.get("/health")
def health() -> Response:
    # Production storage is the first missing gate. Auth alone cannot establish readiness.
    raise auth.StorageError()

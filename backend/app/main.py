"""Standalone HTTP composition. Importing this module opens no storage."""

from collections.abc import Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException

from .api import router
from .auth import AuthService
from .config import Settings
from .http_security import SecurityBoundary, http_error, validation_error


def create_app(
    *,
    auth_factory: Callable[[Settings], AuthService] | None = None,
    settings: Settings | None = None,
) -> FastAPI:
    """Publish the single service only after the startup transaction commits."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.auth_service = None
        if auth_factory is not None:
            try:
                config = settings or Settings()
                service = await run_in_threadpool(auth_factory, config)
                if not isinstance(service, AuthService):
                    raise TypeError
                await run_in_threadpool(service.invalidate_all_sessions)
            except Exception:
                raise RuntimeError("Authentication startup failed.") from None
            app.state.cookie_seconds = config.session_minutes * 60
            app.state.auth_service = service
        try:
            yield
        finally:
            app.state.auth_service = None

    app = FastAPI(
        lifespan=lifespan,
        debug=False,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        redirect_slashes=False,
        exception_handlers={HTTPException: http_error, RequestValidationError: validation_error},
    )
    app.state.auth_service = None
    app.add_middleware(SecurityBoundary)
    app.include_router(router)
    return app


app = create_app()

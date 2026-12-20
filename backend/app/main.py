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


def create_production_app(settings: Settings | None = None) -> FastAPI:
    """Release composition (I6). Run with:

        uvicorn backend.app.main:create_production_app --factory --host 127.0.0.1 --port 8000
    """
    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles

    from . import runtime as runtime_module
    from .config import REPO_ROOT
    from .workspace import AppError, app_error_handler
    from .workspace import router as workspace_router

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.auth_service = None
        app.state.runtime = None
        try:
            config = settings or Settings()
            rt = await run_in_threadpool(runtime_module.prepare, config)
        except Exception:
            raise RuntimeError("KAVACH startup failed; check storage, trust registry and Cedar.") from None
        app.state.cookie_seconds = config.session_minutes * 60
        app.state.auth_service = rt.auth
        app.state.runtime = rt
        try:
            yield
        finally:
            app.state.runtime = None
            app.state.auth_service = None

    app = FastAPI(
        lifespan=lifespan,
        debug=False,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        redirect_slashes=False,
        exception_handlers={
            HTTPException: http_error,
            RequestValidationError: validation_error,
            AppError: app_error_handler,
        },
    )
    app.state.auth_service = None
    app.state.runtime = None
    app.add_middleware(SecurityBoundary)
    # Workspace routes first so its real /health replaces the I5 placeholder.
    app.include_router(workspace_router)
    app.include_router(router)

    dist = REPO_ROOT / "frontend" / "dist"
    index = dist / "index.html"
    if index.is_file() and (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/", include_in_schema=False)
        def spa_index() -> FileResponse:
            return FileResponse(index, media_type="text/html")

    return app


app = create_app()

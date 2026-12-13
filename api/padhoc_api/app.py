"""FastAPI application factory."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.staticfiles import StaticFiles

from padhoc_api import __version__, embedded_worker
from padhoc_api.client_ip import ClientIPFromHeader, ForwardedProto
from padhoc_api.mcp_server import PadhocMCP
from padhoc_api.routers import (
    admin,
    agent,
    analysis,
    approvals,
    auth,
    feeds,
    files,
    grants,
    lists,
    sources,
    workspaces,
)
from padhoc_core.config import Settings, get_settings
from padhoc_core.db import Database, get_database
from padhoc_core.errors import PadhocError
from padhoc_core.jobs import get_app as get_jobs_app
from padhoc_core.logging import configure_logging
from padhoc_core.services import auth as auth_service
from padhoc_core.storage import S3Storage, Storage, get_storage

log = logging.getLogger("padhoc.api")


def create_app(
    *,
    settings: Settings | None = None,
    database: Database | None = None,
    storage: Storage | None = None,
    jobs: Any = None,
) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.settings = settings
        app.state.database = database or get_database()
        app.state.storage = storage or get_storage()
        app.state.jobs = jobs or get_jobs_app()
        if isinstance(app.state.storage, S3Storage) and (
            settings.s3_create_bucket or not settings.is_production
        ):
            try:
                app.state.storage.ensure_bucket()
            except Exception as exc:
                log.warning("could not ensure bucket %s: %s", settings.s3_bucket, exc)
        await _announce_setup_link(app.state.database, settings)
        mcp: PadhocMCP = app.state.mcp
        async with app.state.jobs.open_async(), mcp.session_manager.run():
            worker = (
                embedded_worker.start(app.state.jobs, settings) if settings.run_worker else None
            )
            try:
                yield
            finally:
                if worker is not None:
                    await embedded_worker.stop(worker)
        await app.state.database.dispose()

    app = FastAPI(
        title="Padhoc",
        version=__version__,
        description="Sealed snapshots for agents: provenance, sealing and approval for lists that feed decisions.",
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.add_middleware(ForwardedProto)
    if settings.client_ip_header:
        app.add_middleware(ClientIPFromHeader, header=settings.client_ip_header)
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    app.add_exception_handler(PadhocError, _padhoc_error)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, _validation_error)  # type: ignore[arg-type]
    app.add_exception_handler(StarletteHTTPException, _http_error)  # type: ignore[arg-type]

    api = "/api/v1"
    app.include_router(auth.router, prefix=api)
    app.include_router(workspaces.router, prefix=api)
    app.include_router(sources.router, prefix=api)
    app.include_router(agent.router, prefix=api)
    app.include_router(approvals.router, prefix=api)
    app.include_router(admin.router, prefix=api)
    app.include_router(grants.router, prefix=api)
    app.include_router(feeds.router, prefix=api)
    app.include_router(files.router, prefix=api)
    app.include_router(lists.router, prefix=api)
    app.include_router(analysis.router, prefix=api)
    # /api/v1/me is the documented alias of /api/v1/auth/me (what the SDKs call).
    app.add_api_route(f"{api}/me", auth.me, methods=["GET"], tags=["auth"])

    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/readyz", include_in_schema=False)
    async def readyz(request: Request) -> JSONResponse:
        from sqlalchemy import text

        try:
            async with request.app.state.database.session() as session:
                await session.execute(text("SELECT 1"))
        except Exception as exc:
            return JSONResponse({"status": "degraded", "database": str(exc)[:200]}, status_code=503)
        return JSONResponse({"status": "ok"})

    mcp = PadhocMCP(
        database or get_database(),
        settings,
        jobs or get_jobs_app(),
        storage=lambda: getattr(app.state, "storage", None),
    )
    app.state.mcp = mcp
    app.add_route("/mcp", mcp.build_transport(), methods=["GET", "POST", "DELETE"], name="mcp")

    _mount_console(app, settings)
    return app


async def _announce_setup_link(database: Database, settings: Settings) -> None:
    """At first start, print the one-time setup link. This is the only link that ever reaches the logs."""
    async with database.session() as session:
        token = await auth_service.ensure_setup_token(session, settings)
        await session.commit()
    if token:
        link = f"{settings.base_url.rstrip('/')}/setup?token={token}"
        banner = "=" * 78
        log.warning(
            "\n%s\nNo users yet. Open this one-time link to create the first admin:\n\n    %s\n\n(valid for %s hours; or run `padhoc-server admin create`)\n%s",
            banner,
            link,
            settings.setup_token_ttl_hours,
            banner,
        )


def _mount_console(app: FastAPI, settings: Settings) -> None:
    """Serve the built console (a Vite SPA) when present, with history-API fallback."""
    console_dir = Path(settings.console_dir) if settings.console_dir else None
    if console_dir is None or not (console_dir / "index.html").is_file():

        @app.get("/", include_in_schema=False)
        async def root() -> dict[str, Any]:
            return {
                "name": "Padhoc",
                "version": __version__,
                "docs": "/api/docs",
                "mcp": "/mcp",
                "console": "not built (set PADHOC_CONSOLE_DIR)",
            }

        return

    assets = console_dir / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="console-assets")
    index = console_dir / "index.html"

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str) -> FileResponse:
        candidate = (console_dir / path).resolve()
        if path and candidate.is_file() and console_dir.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})


async def _padhoc_error(request: Request, exc: PadhocError) -> JSONResponse:
    return JSONResponse({"error": exc.to_dict()}, status_code=exc.status)


async def _validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    problems = [
        {"loc": [str(p) for p in e.get("loc", [])], "message": e.get("msg"), "type": e.get("type")}
        for e in exc.errors()
    ]
    first = problems[0] if problems else {}
    message = (
        f"{'.'.join(first.get('loc', [])[1:]) or 'body'}: {first.get('message')}"
        if first
        else "invalid request"
    )
    return JSONResponse(
        {
            "error": {
                "code": "invalid_request",
                "message": message,
                "details": {"problems": problems},
            }
        },
        status_code=422,
    )


async def _http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    code = {401: "unauthorized", 403: "forbidden", 404: "not_found", 405: "method_not_allowed"}.get(
        exc.status_code, "http_error"
    )
    return JSONResponse(
        {"error": {"code": code, "message": str(exc.detail)}},
        status_code=exc.status_code,
        headers=getattr(exc, "headers", None),
    )


app: FastAPI | None = None


def get_asgi_app() -> FastAPI:
    """Entry point for ``uvicorn padhoc_api.app:get_asgi_app --factory``."""
    global app  # noqa: PLW0603
    if app is None:
        app = create_app()
    return app

"""FastAPI application factory.

The app is built around an explicit ``Settings`` object and its own SQLAlchemy
engine/session factory stored on ``app.state`` (no process-wide globals), which
keeps tests and multiple deployments isolated.
"""

from __future__ import annotations

import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import Response
from starlette.types import Scope

from configs import Settings, get_settings
from database.migrations import run_migrations
from server.routes import router as api_router

#: paths that never require authentication
PUBLIC_PATHS = {"/api/health"}


class SPAStaticFiles(StaticFiles):
    """Serve the built SPA, falling back to index.html for client-side routes."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code == 404 and path != "index.html":
                return await super().get_response("index.html", scope)
            raise


def make_engine(database_url: str) -> Engine:
    kwargs: dict = {"pool_pre_ping": True}
    if database_url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    return create_engine(database_url, **kwargs)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    engine = make_engine(settings.database_url)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        run_migrations(engine)
        yield
        engine.dispose()

    app = FastAPI(
        title="NEXUS LAB API",
        description="Autonomous Agentic AI Research Laboratory",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = sessionmaker(bind=engine, expire_on_commit=False)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    windows: dict[str, deque[float]] = defaultdict(deque)

    @app.middleware("http")
    async def security(request: Request, call_next):
        path = request.url.path
        if path.startswith("/api") and path not in PUBLIC_PATHS:
            if settings.api_key:
                header = request.headers.get("authorization", "")
                if header != f"Bearer {settings.api_key}":
                    return JSONResponse({"detail": "unauthorized"}, status_code=401)
            client = request.client.host if request.client else "unknown"
            now = time.monotonic()
            window = windows[client]
            while window and now - window[0] > 60:
                window.popleft()
            if len(window) >= settings.rate_limit_per_minute:
                return JSONResponse({"detail": "rate limit exceeded"}, status_code=429)
            window.append(now)
        return await call_next(request)

    app.include_router(api_router)

    frontend_dir = Path(settings.frontend_dist)
    if frontend_dir.is_dir():
        # mounted last: every /api route above takes precedence
        app.mount("/", SPAStaticFiles(directory=frontend_dir, html=True), name="frontend")

    return app

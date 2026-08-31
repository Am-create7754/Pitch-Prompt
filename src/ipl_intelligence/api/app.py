"""The FastAPI product API: `uvicorn ipl_intelligence.api.app:app`. Adapts the
existing Phase 0-10 engine into HTTP -- see module docstrings in `api/` for the
"why" behind each design choice, and docs/ARCHITECTURE.md "Phase 11" for the full
request-flow diagram.
"""

from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path

import duckdb
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from ipl_intelligence.ai.agent import create_agent
from ipl_intelligence.api.errors import register_exception_handlers
from ipl_intelligence.api.routers import ask, compare, health, leaderboards, matches, players

DEFAULT_PROCESSED_DIR = Path("data/processed")
_DEFAULT_ALLOWED_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]
"""The Vite dev server's default origin. Overridable via `IPL_API_CORS_ORIGINS`
(comma-separated) -- this is a local dev product (this phase's requirement 37: no
enterprise security infrastructure), not a public multi-tenant deployment, so a
small fixed allow-list is enough."""


@asynccontextmanager
async def lifespan(app: FastAPI):
    processed_dir = Path(os.environ.get("IPL_PROCESSED_DIR", str(DEFAULT_PROCESSED_DIR)))
    db_path = processed_dir / "ipl.duckdb"
    app.state.processed_dir = processed_dir
    if db_path.exists():
        app.state.connection = duckdb.connect(str(db_path), read_only=True)
        app.state.agent = create_agent(app.state.connection, use_ai=True)
    else:
        app.state.connection = None
        app.state.agent = None
    try:
        yield
    finally:
        if app.state.connection is not None:
            app.state.connection.close()


def create_app() -> FastAPI:
    app = FastAPI(
        title="IPL Intelligence API",
        description="Evidence-grounded IPL analytics -- deterministic by default, AI-assisted where genuinely useful.",
        version="0.11.0",
        lifespan=lifespan,
    )

    origins_env = os.environ.get("IPL_API_CORS_ORIGINS")
    allowed_origins = [o.strip() for o in origins_env.split(",")] if origins_env else _DEFAULT_ALLOWED_ORIGINS
    app.add_middleware(
        CORSMiddleware, allow_origins=allowed_origins, allow_credentials=False,
        allow_methods=["GET", "POST"], allow_headers=["*"],
    )

    register_exception_handlers(app)

    db_lock = asyncio.Lock()
    """Serializes every /api request end to end (route handler included) behind the
    shared, process-lifetime DuckDB connection and Agent (`api.app.lifespan`) -- a
    DuckDB connection object is NOT safe for truly concurrent queries from multiple
    threads, and FastAPI dispatches sync route handlers to a thread pool, so two
    browser requests arriving close together (a real, reproducible case: React
    18/19 StrictMode's dev-mode double-effect firing two `/api/matches/{id}` calls
    back to back) can otherwise interleave result-set reads on the same connection
    and come back with garbled/spurious errors. A dependency-scoped lock was tried
    first and did NOT fix this (its held-duration relative to the actual route
    handler call turned out to be unreliable) -- an HTTP middleware wraps the
    entire request, including the awaited handler dispatch, so this is the one
    place a lock here is guaranteed correct. See docs/DECISIONS.md "Phase 11:
    shared DuckDB connection needs a request lock" -- a per-request connection
    would also fix this, but the `Agent` (~400ms to reconstruct, mostly AI
    provider client setup) cannot be cheaply rebuilt per request."""

    @app.middleware("http")
    async def _serialize_database_access(request: Request, call_next):
        if not request.url.path.startswith("/api/") or request.url.path in ("/api/health",):
            return await call_next(request)
        async with db_lock:
            return await call_next(request)

    app.include_router(health.router, prefix="/api", tags=["meta"])
    app.include_router(ask.router, prefix="/api", tags=["ask"])
    app.include_router(players.router, prefix="/api", tags=["players"])
    app.include_router(matches.router, prefix="/api", tags=["matches"])
    app.include_router(compare.router, prefix="/api", tags=["compare"])
    app.include_router(leaderboards.router, prefix="/api", tags=["leaderboards"])

    return app


app = create_app()

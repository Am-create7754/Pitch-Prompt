"""The FastAPI product API: `uvicorn ipl_intelligence.api.app:app`. Adapts the
existing Phase 0-10 engine into HTTP -- see module docstrings in `api/` for the
"why" behind each design choice, and docs/ARCHITECTURE.md "Phase 11" for the full
request-flow diagram.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path

import duckdb
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from ipl_intelligence.ai.agent import create_agent
from ipl_intelligence.api.errors import register_exception_handlers
from ipl_intelligence.api.routers import ask, compare, health, leaderboards, matches, matchcentre, players, research, search

logger = logging.getLogger("ipl_intelligence.api")
"""Phase 12 observability (requirement 20): one structured line per request --
method, path, status, duration. Deliberately never logs a request body, a header, a
question's text, an AI prompt, or any secret -- see `_log_requests` below. Configure
verbosity/handlers the normal Python `logging` way (e.g. `logging.basicConfig` before
`uvicorn` starts, or `--log-config`); this module only calls `logger.info`/`.warning`,
it never configures handlers itself, so it never fights an operator's own logging
setup."""

DEFAULT_PROCESSED_DIR = Path("data/processed")
_DEFAULT_ALLOWED_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]
"""The Vite dev server's default origin. Overridable via `IPL_API_CORS_ORIGINS`
(comma-separated) -- this is a local dev product (this phase's requirement 37: no
enterprise security infrastructure), not a public multi-tenant deployment, so a
small fixed allow-list is enough."""


SEARCH_WARMUP_ENV_VAR = "IPL_SEARCH_WARMUP"
"""Set to "0" to skip the Phase 13 Detective fact-cache warm-up at startup."""


def _warm_search_cache(connection: duckdb.DuckDBPyConnection) -> None:
    """Phase 13: precompute every match's Detective facts once (measured 6-14s for
    the whole dataset, depending on machine load). Failure only means the first
    search computes lazily."""
    from ipl_intelligence.search.patterns import warm_fact_cache

    started = time.perf_counter()
    try:
        count = warm_fact_cache(connection)
        logger.info("search warm-up: %d matches in %.1fs", count, time.perf_counter() - started)
    except Exception:
        logger.warning("search warm-up failed; Detective searches will compute lazily", exc_info=True)


WARMUP_CHUNK = 100
"""Matches per warm-up step -- the longest a request can wait behind the warm-up."""


async def _warm_search_cache_serialized(app: FastAPI) -> None:
    """Warms the cache in CHUNKS, each one holding the request lock
    (`app.state.db_lock`) on the one shared connection in a worker thread -- exactly
    like a request. `asyncio.Lock` is FIFO, so a request queued meanwhile runs between
    chunks instead of waiting for the whole build, and a Detective request computes
    only its still-missing matches (the warm-up then skips them) -- never a duplicate
    concurrent build. See docs/DECISIONS.md "Phase 13: startup warm-up must be
    serialized" for the two earlier designs that failed in real use."""
    from ipl_intelligence.search.patterns import get_match_facts

    started = time.perf_counter()
    connection = app.state.connection
    try:
        # Phase 15: the two Player DNA populations (~1.5 s in total), one lock-held step
        # per role, so the first DNA request never pays for the cold build.
        from ipl_intelligence.dna.archetypes import archetype_model
        from ipl_intelligence.dna.features import population

        for role in ("batting", "bowling"):
            async with app.state.db_lock:
                await asyncio.to_thread(population, role, connection)
            async with app.state.db_lock:  # Phase 16: the role's archetype model (~1-2 s)
                await asyncio.to_thread(archetype_model, role, connection)
        logger.info("dna warm-up: %.1fs", time.perf_counter() - started)
    except Exception:
        logger.warning("dna warm-up failed; Player DNA will compute lazily", exc_info=True)
    try:
        async with app.state.db_lock:
            ids = await asyncio.to_thread(
                lambda: [r[0] for r in connection.execute("SELECT match_id FROM matches ORDER BY start_date, match_id").fetchall()]
            )
        for start in range(0, len(ids), WARMUP_CHUNK):
            async with app.state.db_lock:
                await asyncio.to_thread(get_match_facts, ids[start : start + WARMUP_CHUNK], connection)
        logger.info("search warm-up: %d matches in %.1fs", len(ids), time.perf_counter() - started)
    except Exception:
        logger.warning("search warm-up failed; Detective searches will compute lazily", exc_info=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    processed_dir = Path(os.environ.get("IPL_PROCESSED_DIR", str(DEFAULT_PROCESSED_DIR)))
    db_path = processed_dir / "ipl.duckdb"
    app.state.processed_dir = processed_dir
    # Phase 18: the all-format international database (its own file; reopened after a sync).
    from ipl_intelligence.matchcentre.db import WorldDatabase

    app.state.world_db = WorldDatabase(Path(os.environ.get("IPL_WORLD_DIR", "data/processed/world")))
    # The request lock is created HERE, inside the event loop that will serve every
    # request -- an asyncio.Lock created at import time binds to whichever loop first
    # contends for it, which breaks when an app object outlives one loop (e.g. several
    # TestClient sessions in one test run).
    app.state.db_lock = asyncio.Lock()
    if db_path.exists():
        app.state.connection = duckdb.connect(str(db_path), read_only=True)
        # DuckDB draws a console progress bar for multi-second queries (the batched
        # Detective reconstruction) -- noise in a server log.
        app.state.connection.execute("SET enable_progress_bar = false")
        app.state.agent = create_agent(app.state.connection, use_ai=True)
    else:
        app.state.connection = None
        app.state.agent = None
    warmup = None
    if app.state.connection is not None and os.environ.get(SEARCH_WARMUP_ENV_VAR, "1") != "0":
        warmup = asyncio.create_task(_warm_search_cache_serialized(app))
    try:
        yield
    finally:
        if warmup is not None and not warmup.done():
            await warmup  # never close the connection under a running warm-up thread
        if app.state.connection is not None:
            app.state.connection.close()
        app.state.world_db.close()


def create_app() -> FastAPI:
    app = FastAPI(
        title="IPL Intelligence API",
        description="Evidence-grounded IPL analytics -- deterministic by default, AI-assisted where genuinely useful.",
        version="0.11.0",
        lifespan=lifespan,
    )

    origins_env = os.environ.get("IPL_API_CORS_ORIGINS")
    allowed_origins = [o.strip() for o in origins_env.split(",")] if origins_env else _DEFAULT_ALLOWED_ORIGINS
    # Phase 18: a Test's ball-by-ball analysis is ~1-2 MB of JSON; gzip cuts it ~10x.
    from fastapi.middleware.gzip import GZipMiddleware

    app.add_middleware(GZipMiddleware, minimum_size=2048)
    app.add_middleware(
        CORSMiddleware, allow_origins=allowed_origins, allow_credentials=False,
        allow_methods=["GET", "POST"], allow_headers=["*"],
    )

    register_exception_handlers(app)

    app.state.db_lock = asyncio.Lock()  # replaced per serving loop in `lifespan`
    """`app.state.db_lock` serializes every /api request end to end (route handler included) behind the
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
        async with request.app.state.db_lock:
            return await call_next(request)

    @app.middleware("http")
    async def _log_requests(request: Request, call_next):
        """One structured log line per request: method, path, status, duration_ms.
        Never the query string, body, headers, or any response content -- a
        question's text/AI answer/tool arguments never reach the log (Phase 12
        requirement 20: "never log ... unnecessary full prompts, hidden reasoning").
        Per-request AI-vs-deterministic routing detail is already exposed in the
        response body itself (`AskMetadata.route`/`.ai_used`, Phase 11) rather than
        duplicated here -- this stays a lightweight access log, not a second copy of
        the API contract."""
        start = time.monotonic()
        try:
            response = await call_next(request)
        except Exception:
            duration_ms = (time.monotonic() - start) * 1000
            logger.exception("request failed method=%s path=%s duration_ms=%.1f", request.method, request.url.path, duration_ms)
            raise
        duration_ms = (time.monotonic() - start) * 1000
        level = logging.WARNING if response.status_code >= 500 else logging.INFO
        logger.log(level, "method=%s path=%s status=%d duration_ms=%.1f", request.method, request.url.path, response.status_code, duration_ms)
        return response

    app.include_router(health.router, prefix="/api", tags=["meta"])
    app.include_router(ask.router, prefix="/api", tags=["ask"])
    app.include_router(players.router, prefix="/api", tags=["players"])
    app.include_router(matches.router, prefix="/api", tags=["matches"])
    app.include_router(compare.router, prefix="/api", tags=["compare"])
    app.include_router(leaderboards.router, prefix="/api", tags=["leaderboards"])
    app.include_router(search.router, prefix="/api", tags=["search"])
    app.include_router(research.router, prefix="/api", tags=["research"])
    app.include_router(matchcentre.router, prefix="/api", tags=["matchcentre"])

    return app


app = create_app()

"""A REAL running `uvicorn` server for benchmarking -- not `TestClient`.

Phase 11's own concurrency bug (see `docs/DECISIONS.md` "Phase 11: shared DuckDB
connection needs a request lock") was only ever reproduced against a real running
server; a `TestClient`-based "fake" concurrency test gave a false pass for a fix that
actually failed live. This module reuses that exact proven pattern
(`tests/unit/test_api_matches.py::test_concurrent_requests_never_return_a_spurious_not_found`)
so Phase 12's latency/load benchmarks measure the real ASGI/HTTP stack, not a
short-circuited test double.
"""

from __future__ import annotations

import socket
import threading
import time
from contextlib import contextmanager

import duckdb
import uvicorn

from ipl_intelligence.ai.provider import AIProvider


@contextmanager
def real_server(connection: duckdb.DuckDBPyConnection, provider: AIProvider | None = None, max_iterations: int = 4):
    """Yields a base URL (`http://127.0.0.1:PORT`) for a real running instance of the
    actual FastAPI app, wired to `connection`/`provider` via dependency overrides (the
    app's own lifespan is skipped -- this reuses the SAME already-open connection the
    rest of a benchmark run uses, rather than opening a second one)."""
    from ipl_intelligence.ai.agent import Agent
    from ipl_intelligence.api.app import app
    from ipl_intelligence.api.dependencies import get_agent, get_connection

    app.dependency_overrides[get_connection] = lambda: connection
    app.dependency_overrides[get_agent] = lambda: Agent(connection=connection, provider=provider, max_iterations=max_iterations)

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        for _ in range(200):
            if server.started:
                break
            time.sleep(0.05)
        if not server.started:
            raise RuntimeError("benchmark uvicorn server did not start within 10s")
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=5)
        app.dependency_overrides.clear()

"""FastAPI dependencies -- the ONE place a route handler gets a DuckDB connection or
the shared `Agent`. Every dependency here wraps an existing Phase 0-10 construct;
none of them reach SQL or the filesystem directly (this phase's requirement 37).

Both handed-out objects are shared, process-lifetime singletons (`api.app.lifespan`)
-- concurrent access to them is serialized by `api.app`'s single-worker request lock
middleware, not by anything in this module. See docs/DECISIONS.md "Phase 11: shared
DuckDB connection needs a request lock" for why a per-request connection wasn't used
instead (the `Agent` is too expensive to reconstruct per request -- ~400ms, mostly
provider client setup -- to amortize any other way).
"""

from __future__ import annotations

from pathlib import Path

import duckdb
from fastapi import Request

from ipl_intelligence.ai.agent import Agent


def get_processed_dir(request: Request) -> Path:
    return request.app.state.processed_dir


def get_connection(request: Request) -> duckdb.DuckDBPyConnection:
    return request.app.state.connection


def get_agent(request: Request) -> Agent | None:
    return request.app.state.agent

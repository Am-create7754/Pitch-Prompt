"""Shared fixtures for Phase 11 API tests (`tests/unit/test_api_*.py`). The API
layer's own risk is wiring/serialization, not business logic (which every other
test file already covers) -- so these run against the REAL local dataset, same
skip-if-absent pattern as every golden test file, via `app.dependency_overrides`
rather than the app's own lifespan (which would open a second, redundant
connection) -- see `ipl_intelligence.api.dependencies`.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import pytest
from fastapi.testclient import TestClient

from ipl_intelligence.ai.agent import Agent
from ipl_intelligence.ai.fake_provider import FakeProvider
from ipl_intelligence.api.app import app
from ipl_intelligence.api.dependencies import get_agent, get_connection

DB_PATH = Path("data/processed/ipl.duckdb")

pytestmark = pytest.mark.skipif(
    not DB_PATH.exists()
    or not duckdb.connect(str(DB_PATH), read_only=True).execute(
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = 'deliveries_resolved'"
    ).fetchone()[0],
    reason="Real processed + analytics-built dataset not present locally -- run "
    "`python -m ipl_intelligence.ingestion --download`, `python -m ipl_intelligence.rules`, "
    "then `python -m ipl_intelligence.analytics build` first.",
)


@pytest.fixture(scope="module")
def api_connection():
    connection = duckdb.connect(str(DB_PATH), read_only=True)
    yield connection
    connection.close()


@pytest.fixture
def api_client(api_connection):
    """A deterministic-only client (`provider=None`) -- the default for every test
    that doesn't specifically exercise the AI route, so no test accidentally
    depends on network access or a configured key."""
    app.dependency_overrides[get_connection] = lambda: api_connection
    app.dependency_overrides[get_agent] = lambda: Agent(connection=api_connection, provider=None, max_iterations=4)
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


@pytest.fixture
def api_client_no_agent(api_connection):
    """Simulates the dataset existing but the agent construction having failed
    (or, equivalently, exercises the `agent is None` branch `/api/ask` handles) --
    used only by the dedicated no-agent test."""
    app.dependency_overrides[get_connection] = lambda: api_connection
    app.dependency_overrides[get_agent] = lambda: None
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def make_ai_client(api_connection, script):
    """Not a fixture itself (it needs a per-test `script`) -- a small factory a test
    calls directly: `client = make_ai_client(api_connection, [...])`."""
    app.dependency_overrides[get_connection] = lambda: api_connection
    app.dependency_overrides[get_agent] = lambda: Agent(connection=api_connection, provider=FakeProvider(script), max_iterations=4)
    return TestClient(app)

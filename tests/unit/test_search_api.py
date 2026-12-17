"""Phase 13 API: `/api/search`, `/api/detective`, capabilities, and `/api/ask`'s
Universal Search routing + follow-up refinement -- against the real dataset, via the
shared Phase 11 API fixtures (tests/unit/conftest.py; skipped if the data is absent)."""

import duckdb

from conftest import DB_PATH
from ipl_intelligence.ai.fake_provider import FakeProvider
from ipl_intelligence.ai.provider import ProviderResponse, ToolCallRequest
from ipl_intelligence.api.app import app
from ipl_intelligence.api.dependencies import get_agent, get_connection
from ipl_intelligence.ai.agent import Agent
from fastapi.testclient import TestClient


def test_search_question(api_client):
    r = api_client.post("/api/search", json={"question": "Find successful 180+ chases"})
    assert r.status_code == 200
    body = r.json()
    assert body["errors"] == [] and body["total_count"] >= body["result_count"] > 0
    assert body["interpretation"]["source"] == "deterministic"
    first = body["items"][0]
    assert first["why_matched"] and first["evidence_ids"][0] in body["evidence"]
    targets = [next(m["value"] for m in i["metrics"] if m["field"] == "target_runs") for i in body["items"]]
    assert targets == sorted(targets, reverse=True) and min(targets) >= 180
    assert body["visualizations"]


def test_search_structured_query_round_trip(api_client):
    first = api_client.post("/api/search", json={"question": "find century partnerships for rcb"}).json()
    again = api_client.post("/api/search", json={"query": first["query"]}).json()
    assert [i["entity_id"] for i in again["items"]] == [i["entity_id"] for i in first["items"]]


def test_search_request_shape_is_validated(api_client):
    assert api_client.post("/api/search", json={}).status_code == 422
    assert api_client.post("/api/search", json={"question": "x", "query": {"target": "match"}}).status_code == 422
    assert api_client.post("/api/search", json={"question": "   "}).status_code == 422
    assert api_client.post("/api/search", json={"question": "q" * 501}).status_code == 422
    assert api_client.post("/api/search", json={"query": {"target": "match", "limit": "lots"}}).status_code == 422
    assert api_client.post("/api/search", json={"query": {"target": "table; drop"}}).status_code == 422


def test_semantic_errors_are_structured_200s(api_client):
    body = api_client.post("/api/search", json={"query": {"target": "match", "conditions": [{"field": "economy", "op": "<", "value": 8}]}}).json()
    assert body["errors"][0]["code"] == "unsupported_condition" and body["items"] == []
    body = api_client.post("/api/search", json={"question": "find spinners with economy below 7"}).json()
    assert body["errors"][0]["code"] == "unsupported_condition"
    body = api_client.post("/api/search", json={"question": "find matches with good vibes"}).json()
    assert body["errors"][0]["code"] == "invalid_query"


def test_detective_endpoint(api_client):
    body = api_client.post("/api/detective", json={"question": "Find chases with a partnership rescue"}).json()
    assert body["errors"] == [] and body["query"]["pattern"] == "partnership_rescue"
    item = body["items"][0]
    assert item["timeline"] and item["why_matched"] and item["pattern_strength"] is not None
    ev = body["evidence"][item["evidence_ids"][0]]
    assert ev["visualization_ref"] in body["visualizations"]
    plain = api_client.post("/api/detective", json={"question": "Find successful 180+ chases"}).json()
    assert plain["errors"] and plain["items"] == []


def test_capabilities_and_patterns(api_client):
    caps = api_client.get("/api/search/capabilities").json()
    assert {c["name"] for c in caps["conditions"]} >= {"target_runs", "wickets", "economy", "runs_required"}
    assert len(caps["patterns"]) == 10
    collapse = next(p for p in caps["patterns"] if p["pattern"] == "collapse")
    assert {t["name"]: t["default"] for t in collapse["thresholds"]} == {"collapse_min_wickets": 4, "collapse_max_runs": 25}
    assert caps["examples"]["search"] and caps["examples"]["detective"]
    assert len(api_client.get("/api/detective/patterns").json()["patterns"]) == 10


def test_ask_routes_a_search_and_refines_it(api_client):
    """The brief's section G flow through /api/ask, on one session."""
    first = api_client.post("/api/ask", json={"question": "Find successful 180+ chases"}).json()
    sid = first["session_id"]
    assert first["route"] == "deterministic" and first["search"]["result_count"] > 0
    assert first["visualizations"]
    base_total = first["search"]["total_count"]

    after = api_client.post("/api/ask", json={"question": "Only after 2020", "session_id": sid}).json()
    assert after["route"] == "context" and after["search"]["query"]["date_from"] == "2021-01-01"
    assert 0 < after["search"]["total_count"] < base_total

    rcb = api_client.post("/api/ask", json={"question": "Only RCB", "session_id": sid}).json()
    q = rcb["search"]["query"]
    assert q["team"] == "rcb" and q["date_from"] == "2021-01-01"
    assert "Royal Challengers Bangalore / Royal Challengers Bengaluru" in " ".join(rcb["search"]["interpretation"]["conditions_described"])

    wk = api_client.post("/api/ask", json={"question": "Where 3 wickets fell before 50", "session_id": sid}).json()
    q = wk["search"]["query"]
    assert q["team"] == "rcb" and q["date_from"] == "2021-01-01"
    assert {c["field"] for c in q["conditions"]} == {"chase_successful", "target_runs", "wickets"}
    assert wk["search"]["total_count"] <= rcb["search"]["total_count"]


def test_search_context_does_not_hijack_a_later_phase6_follow_up(api_client):
    first = api_client.post("/api/ask", json={"question": "Find successful 180+ chases"}).json()
    sid = first["session_id"]
    other = api_client.post("/api/ask", json={"question": "Virat Kohli batting stats", "session_id": sid}).json()
    assert other.get("search") is None
    follow = api_client.post("/api/ask", json={"question": "in 2016", "session_id": sid}).json()
    assert follow.get("search") is None  # refines the Kohli question, not the stale search


def test_phase6_questions_still_route_to_phase6(api_client):
    for question in ("Virat Kohli batting stats", "Who has the best economy in the death overs?", "Kohli vs Bumrah"):
        body = api_client.post("/api/ask", json={"question": question}).json()
        assert body.get("search") is None, question


def test_ask_search_never_calls_ai_even_with_a_provider(api_connection):
    provider = FakeProvider([])
    app.dependency_overrides[get_connection] = lambda: api_connection
    app.dependency_overrides[get_agent] = lambda: Agent(connection=api_connection, provider=provider, max_iterations=4)
    try:
        with TestClient(app) as client:
            body = client.post("/api/ask", json={"question": "Find matches with a late collapse"}).json()
    finally:
        app.dependency_overrides.clear()
    assert body["search"]["query"]["pattern"] == "late_collapse" and provider.calls == []


def test_search_endpoint_ai_assisted_and_use_ai_false(api_connection):
    call = ToolCallRequest(id="c1", name="build_cricket_query", arguments={"target": "match", "pattern": "close_finish", "team": "kkr", "season": "2016"})
    provider = FakeProvider([ProviderResponse(tool_calls=(call,))])
    app.dependency_overrides[get_connection] = lambda: api_connection
    app.dependency_overrides[get_agent] = lambda: Agent(connection=api_connection, provider=provider, max_iterations=4)
    try:
        with TestClient(app) as client:
            question = "kkr games in 2016 that went right down to the wire"
            off = client.post("/api/search", json={"question": question, "use_ai": False}).json()
            on = client.post("/api/search", json={"question": question}).json()
    finally:
        app.dependency_overrides.clear()
    assert off["errors"][0]["code"] == "invalid_query" and len(provider.calls) == 1  # only the use_ai call reached the provider
    assert on["interpretation"]["source"] == "ai_assisted" and on["errors"] == []
    assert all("Kolkata Knight Riders" in i["display_label"] for i in on["items"])


def test_startup_warmup_function(api_connection, caplog):
    import logging

    from ipl_intelligence.api.app import _warm_search_cache
    from ipl_intelligence.search import patterns

    with caplog.at_level(logging.INFO, logger="ipl_intelligence.api"):
        _warm_search_cache(api_connection)
    assert "search warm-up" in caplog.text
    identity = patterns._database_identity(api_connection)
    cached = next(v for (ident, _t), v in patterns._FACT_CACHE.items() if ident == identity)
    assert len(cached) == api_connection.execute("SELECT COUNT(*) FROM matches").fetchone()[0]


def test_refine_endpoint(api_client):
    base = api_client.post("/api/search", json={"question": "Find successful 180+ chases"}).json()
    refined = api_client.post("/api/search/refine", json={"query": base["query"], "text": "Only after 2020"}).json()
    assert refined["query"]["date_from"] == "2021-01-01" and refined["total_count"] < base["total_count"]
    bad = api_client.post("/api/search/refine", json={"query": base["query"], "text": "tell me a joke"}).json()
    assert bad["errors"][0]["code"] == "invalid_query" and bad["items"] == []
    assert api_client.post("/api/search/refine", json={"query": base["query"], "text": ""}).status_code == 422


def test_startup_warmup_is_serialized_with_requests(monkeypatch):
    """Regression: the warm-up once ran on a free thread, so a request arriving during
    it rebuilt the same facts concurrently and both crawled (> 45s). It now holds the
    request lock: the first request waits for the ONE build, then runs warm."""
    from ipl_intelligence.search import patterns

    monkeypatch.setenv("IPL_SEARCH_WARMUP", "1")
    patterns.clear_fact_cache()
    with TestClient(app) as client:  # the real lifespan: its own connection + warm-up task
        body = client.post("/api/detective", json={"question": "Find matches with a late collapse"}).json()
        assert body["errors"] == [] and body["total_count"] > 100
        caches = [v for (ident, _t), v in patterns._FACT_CACHE.items() if ident is not None]
    # counted on a SEPARATE connection: the app's connection must only ever be used
    # under its request lock (a query from here could interleave with a warm-up chunk)
    with duckdb.connect(str(DB_PATH), read_only=True) as own:
        expected = own.execute("SELECT COUNT(*) FROM matches").fetchone()[0]
    assert caches and len(caches[0]) == expected

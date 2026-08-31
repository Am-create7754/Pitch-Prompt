"""`/api/matches/*`."""

import concurrent.futures
import socket
import threading
import time

import httpx
import uvicorn


def test_search(api_client):
    r = api_client.get("/api/matches/search", params={"q": "1082591"})
    assert r.status_code == 200
    assert any(hit["id"] == "1082591" for hit in r.json())


def test_detail(api_client):
    r = api_client.get("/api/matches/1082591")
    assert r.status_code == 200
    body = r.json()
    assert body["match"]["teams"] == ["Sunrisers Hyderabad", "Royal Challengers Bangalore"]
    assert body["match"]["winner"] == "Sunrisers Hyderabad"
    assert "score_progression" in body["visualizations"]
    assert "chase_pressure" in body["visualizations"]
    assert "collapse_highlight" in body["visualizations"]


def test_detail_unknown_match_returns_404(api_client):
    r = api_client.get("/api/matches/does-not-exist")
    assert r.status_code == 404
    assert r.json()["code"] == "not_found"


def test_investigate_post(api_client):
    r = api_client.post("/api/matches/1082591/investigate", json={"investigation_type": "loss_analysis"})
    assert r.status_code == 200
    body = r.json()
    assert body["investigation"]["investigation_type"] == "loss_analysis"
    assert "Royal Challengers Bangalore" in body["investigation"]["conclusion"]


def test_investigate_get(api_client):
    r = api_client.get("/api/matches/1082591/investigate", params={"investigation_type": "turning_point_analysis"})
    assert r.status_code == 200
    assert r.json()["investigation"]["investigation_type"] == "turning_point_analysis"


def test_investigate_with_team_focus_rejects_actual_winner(api_client):
    r = api_client.post("/api/matches/1082591/investigate", json={"investigation_type": "loss_analysis", "team_focus": "Sunrisers Hyderabad"})
    assert r.status_code == 200
    assert "did not lose" in r.json()["investigation"]["conclusion"]


def test_concurrent_requests_never_return_a_spurious_not_found(api_connection):
    """Regression test (docs/DECISIONS.md "Phase 11: shared DuckDB connection needs
    a request lock"): a real match_id hit by many concurrent requests must never
    404 or error -- this is exactly the pattern React 18/19 StrictMode's dev-mode
    double-effect produces (two near-simultaneous requests for the same route).

    Deliberately does NOT use `TestClient` -- httpx's `TestClient` drives the ASGI
    app through its own transport per call and does not faithfully reproduce
    uvicorn's single-event-loop-per-process concurrency model that the real fix
    (an `asyncio.Lock`-based HTTP middleware, `api.app._serialize_database_access`)
    depends on; a `TestClient` + threadpool version of this test passed even
    against a version of the fix that did NOT work against a real running server.
    This spins up a real `uvicorn.Server` in a background thread instead."""
    from ipl_intelligence.api.app import app
    from ipl_intelligence.api.dependencies import get_agent, get_connection

    app.dependency_overrides[get_connection] = lambda: api_connection
    app.dependency_overrides[get_agent] = lambda: None

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.05)
        assert server.started, "uvicorn server did not start in time"

        def _fetch():
            return httpx.get(f"http://127.0.0.1:{port}/api/matches/1082591", timeout=10)

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            responses = list(pool.map(lambda _: _fetch(), range(24)))
    finally:
        server.should_exit = True
        thread.join(timeout=5)
        app.dependency_overrides.clear()

    bad = [(r.status_code, r.text[:200]) for r in responses if r.status_code != 200]
    assert bad == []
    assert all(r.json()["match"]["match_id"] == "1082591" for r in responses)


def test_match_story(api_client):
    r = api_client.get("/api/matches/1082591/story", params={"depth": "analysis"})
    assert r.status_code == 200
    body = r.json()
    assert body["story"]["story_type"] == "match_story"
    assert body["story"]["match_story"]["match_id"] == "1082591"

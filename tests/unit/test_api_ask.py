"""`/api/ask` -- the main intelligence endpoint (Phase 11 requirement 7)."""

from ipl_intelligence.ai.provider import ProviderResponse, ToolCallRequest
from conftest import make_ai_client


def test_simple_deterministic_question(api_client):
    r = api_client.post("/api/ask", json={"question": "Virat Kohli vs Rabada", "ai_enabled": False})
    assert r.status_code == 200
    body = r.json()
    assert body["route"] == "deterministic"
    assert body["investigation"] is None
    assert body["story"] is None
    assert body["simple_result"]["result"]["runs"] == 124
    assert body["session_id"]


def test_followup_question_reuses_session(api_client):
    r1 = api_client.post("/api/ask", json={"question": "Virat Kohli vs Rabada", "ai_enabled": False})
    session_id = r1.json()["session_id"]
    r2 = api_client.post("/api/ask", json={"question": "what about at the death?", "session_id": session_id, "ai_enabled": False})
    assert r2.status_code == 200
    body = r2.json()
    assert body["route"] == "context"
    assert body["simple_result"]["result"]["batter_display_name"] == "V Kohli"


def test_investigation_question(api_client):
    r = api_client.post("/api/ask", json={"question": "Why did Royal Challengers Bangalore lose match 1082591?", "ai_enabled": False})
    body = r.json()
    assert body["route"] == "deterministic"
    assert body["investigation"] is not None
    assert body["investigation"]["investigation_type"] == "loss_analysis"


def test_story_question(api_client):
    r = api_client.post("/api/ask", json={"question": "Compare Virat Kohli and RG Sharma deeply", "ai_enabled": False})
    body = r.json()
    assert body["route"] == "deterministic"
    assert body["story"] is not None
    assert body["story"]["story_type"] == "player_comparison"


def test_unsupported_concept(api_client):
    r = api_client.post("/api/ask", json={"question": "Who is the most clutch IPL player ever?", "ai_enabled": False})
    body = r.json()
    assert body["route"] == "blocked"
    assert "clutch" in body["answer"]


def test_ambiguous_entity_still_returns_200_with_blocked_route(api_client):
    r = api_client.post("/api/ask", json={"question": "Kohli vs Rabada", "ai_enabled": False})
    body = r.json()
    assert body["route"] == "deterministic"
    assert "T Kohli" in body["answer"] and "V Kohli" in body["answer"]


def test_blank_question_is_rejected(api_client):
    r = api_client.post("/api/ask", json={"question": "   "})
    assert r.status_code == 422


def test_no_agent_configured_does_not_crash(api_client_no_agent):
    r = api_client_no_agent.post("/api/ask", json={"question": "Virat Kohli career stats"})
    assert r.status_code == 200
    body = r.json()
    assert body["route"] == "blocked"
    assert "not built" in body["answer"] or "not ready" in body["answer"].lower() or "dataset" in body["answer"].lower()


def test_ai_route_via_fake_provider(api_connection):
    script = [
        ProviderResponse(
            tool_calls=(ToolCallRequest(id="1", name="matchup_discovery", arguments={"player": "RG Sharma", "discovery_role": "batter", "metric": "dismissals", "limit": 3}),)
        ),
        ProviderResponse(text="SP Narine has dismissed RG Sharma the most, based on the matchup_discovery tool."),
    ]
    client = make_ai_client(api_connection, script)
    try:
        r = client.post("/api/ask", json={"question": "Who has troubled RG Sharma the most in IPL?", "ai_enabled": True})
        assert r.status_code == 200
        body = r.json()
        assert body["route"] == "ai"
        assert body["metadata"]["ai_used"] is True
        assert "SP Narine" in body["answer"]
        assert body["warnings"] == []
    finally:
        client.app.dependency_overrides.clear()


def test_ai_disabled_forces_deterministic_even_with_provider(api_connection):
    from ipl_intelligence.ai.agent import Agent
    from ipl_intelligence.ai.fake_provider import FakeProvider
    from ipl_intelligence.api.app import app
    from ipl_intelligence.api.dependencies import get_agent, get_connection
    from fastapi.testclient import TestClient

    app.dependency_overrides[get_connection] = lambda: api_connection
    app.dependency_overrides[get_agent] = lambda: Agent(connection=api_connection, provider=FakeProvider([ProviderResponse(text="should never be reached")]), max_iterations=4)
    try:
        with TestClient(app) as client:
            r = client.post("/api/ask", json={"question": "some open-ended question with no clean parse", "ai_enabled": False})
            assert r.json()["metadata"]["ai_used"] is False
    finally:
        app.dependency_overrides.clear()

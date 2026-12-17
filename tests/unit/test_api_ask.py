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
    # V Kohli is used (by far the most appearances) and the choice is stated.
    assert body["interpretation"]["confidence"] == "medium"
    assert any("T Kohli" in a for a in body["interpretation"]["assumptions"])
    assert any("T Kohli" in o["question"] for o in body["interpretation"]["options"])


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
        r = client.post("/api/ask", json={"question": "Which bowler has been RG Sharma's biggest headache in the IPL?", "ai_enabled": True})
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


def test_simple_results_carry_context_and_python_computed_differences(api_client):
    """The dashboard views need to know WHAT was executed (not guess from row shape),
    and a comparison's Delta column is computed server-side (CLAUDE.md rule 1)."""
    cmp = api_client.post("/api/ask", json={"question": "Compare V Kohli and RG Sharma"}).json()["simple_result"]
    assert cmp["context"]["intent"] == "compare_players" and cmp["context"]["stat_type"] == "batting"
    a, b = cmp["result"]
    assert cmp["differences"]["runs"] == a["runs"] - b["runs"]
    assert abs(cmp["differences"]["strike_rate"] - (a["strike_rate"] - b["strike_rate"])) < 1e-9
    lb = api_client.post("/api/ask", json={"question": "Who has the best economy in the death overs?"}).json()["simple_result"]
    assert lb["context"] == {"intent": "leaderboard", "stat_type": "bowling", "metric": "economy", "phase": "death", "season": None, "limit": 10}
    assert "differences" not in lb
    prof = api_client.post("/api/ask", json={"question": "MS Dhoni stats"}).json()["simple_result"]
    assert prof["context"]["intent"] == "player_stats" and prof["result"]["display_name"] == "MS Dhoni"


def test_record_search_context_carries_the_row_cap(api_client):
    """A record search is capped by the engine; the client needs the cap to say "first
    10 shown" rather than imply a capped list is every match (there are more than 10
    successful chases of 200+)."""
    sr = api_client.post("/api/ask", json={"question": "Show successful chases above 200"}).json()["simple_result"]
    assert sr["context"]["intent"] == "record_search" and sr["context"]["limit"] == 10
    assert len(sr["result"]) == 10
    mx = api_client.post("/api/ask", json={"question": "MS Dhoni stats"}).json()["simple_result"]
    assert mx["context"]["limit"] is None


def test_career_story_names_its_subject_player_id(api_client):
    story = api_client.post("/api/ask", json={"question": "Tell me V Kohli's IPL career story"}).json()["story"]
    assert story["story_type"] == "player_career" and story["subject_player_ids"] == ["ba607b88"]


def test_ambiguous_wording_returns_clarify_route_with_grounded_options(api_client):
    body = api_client.post("/api/ask", json={"question": "best batters", "ai_enabled": False}).json()
    assert body["route"] == "clarify"
    assert body["simple_result"] is None
    interp = body["interpretation"]
    assert interp["confidence"] == "low"
    assert [o["question"] for o in interp["options"]] == ["most runs", "highest batting strike rate", "highest batting average"]
    assert all(o["label"] for o in interp["options"])


def test_medium_confidence_answer_carries_its_interpretation(api_client):
    body = api_client.post("/api/ask", json={"question": "who bowls best in the end overs", "ai_enabled": False}).json()
    assert body["route"] == "deterministic"
    assert body["simple_result"]["context"]["intent"] == "leaderboard"
    interp = body["interpretation"]
    assert interp["confidence"] == "medium"
    assert interp["canonical_question"] == "best economy in the death overs"
    assert any("death overs (overs 16–20)" in a for a in interp["assumptions"])


def test_unavailable_data_is_explained_not_answered(api_client):
    body = api_client.post("/api/ask", json={"question": "fastest ball bowled in ipl", "ai_enabled": False}).json()
    assert body["route"] == "clarify"
    assert "Ball speed" in body["interpretation"]["unavailable"][0]
    assert "{" not in body["answer"]

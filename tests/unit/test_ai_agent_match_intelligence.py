"""Unit tests for the agent's Phase 8 routing -- a recognized match-intelligence
question routes deterministically (no AI call), and the AI tool loop can call the
match-intelligence tools when a question needs interpretation."""

from ipl_intelligence.ai.agent import Agent
from ipl_intelligence.ai.fake_provider import FakeProvider
from ipl_intelligence.ai.model import Route
from ipl_intelligence.ai.provider import ProviderResponse, ToolCallRequest
from ipl_intelligence.ai.session import ConversationSession


def test_what_happened_in_match_is_deterministic(match_intelligence_db):
    provider = FakeProvider(script=[ProviderResponse(text="should never be reached")])
    agent = Agent(connection=match_intelligence_db, provider=provider, max_iterations=4)
    response = agent.ask("What happened in match mi1?")
    assert response.route == Route.DETERMINISTIC
    assert provider.calls == []
    assert "Home" in response.answer and "Away" in response.answer
    assert response.tools_executed[0].tool == "inspect_match"


def test_unknown_match_id_is_handled_gracefully(match_intelligence_db):
    agent = Agent(connection=match_intelligence_db, provider=None, max_iterations=4)
    response = agent.ask("What happened in match zzz-does-not-exist?")
    assert response.route == Route.DETERMINISTIC
    assert response.tools_executed[0].ok is False
    assert "not" in response.answer.lower() or "match" in response.answer.lower()


def test_ai_route_can_call_inspect_match_tool(match_intelligence_db):
    script = [
        ProviderResponse(tool_calls=(ToolCallRequest(id="1", name="inspect_match", arguments={"match_id": "mi1"}),)),
        ProviderResponse(text="Away won a close chase, reaching 37 with 1 wicket down, based on the inspect_match result."),
    ]
    agent = Agent(connection=match_intelligence_db, provider=FakeProvider(script), max_iterations=4)
    response = agent.ask("Tell me an interesting analytical story about match mi1 and its chase")
    assert response.route == Route.AI
    assert response.tools_executed[0].tool == "inspect_match"
    assert response.tools_executed[0].ok is True
    assert response.warnings == []

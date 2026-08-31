"""Unit tests for the agent's Phase 10 story routing -- a recognized story question
routes deterministically (no AI call), the AI tool loop can call the single high-level
`story` tool, grounding still catches an unsupported numeric claim sourced from story
evidence, ambiguous/unresolvable players are surfaced (never guessed), match/team
context carries across a follow-up, and deterministic stories work with no provider
configured at all (the no-key requirement).
"""

from ipl_intelligence.ai.agent import Agent
from ipl_intelligence.ai.fake_provider import FakeProvider
from ipl_intelligence.ai.model import Route
from ipl_intelligence.ai.provider import ProviderResponse, ToolCallRequest
from ipl_intelligence.ai.session import ConversationSession


def test_compare_deeply_is_deterministic(synthetic_analytics_db):
    provider = FakeProvider(script=[ProviderResponse(text="should never be reached")])
    agent = Agent(connection=synthetic_analytics_db, provider=provider, max_iterations=4)
    response = agent.ask("Compare Player One and Player Two deeply and prove your conclusions.")
    assert response.route == Route.DETERMINISTIC
    assert provider.calls == []
    assert response.story is not None
    assert response.story.story_type.value == "player_comparison"
    assert response.tools_executed[0].tool == "story"
    assert response.tools_executed[0].ok is True


def test_deterministic_story_works_with_no_provider_at_all(synthetic_analytics_db):
    agent = Agent(connection=synthetic_analytics_db, provider=None, max_iterations=4)
    response = agent.ask("Player One's career story")
    assert response.route == Route.DETERMINISTIC
    assert response.story is not None
    assert response.story.story_type.value == "player_career"


def test_plain_compare_still_routes_to_the_ordinary_phase6_path(synthetic_analytics_db):
    """A plain "compare X and Y" (no story-flavored keyword) must still produce the
    normal Phase 4 side-by-side comparison, not a Phase 10 story -- confirms Phase 10
    didn't hijack Phase 6's existing behavior."""
    agent = Agent(connection=synthetic_analytics_db, provider=None, max_iterations=4)
    response = agent.ask("Compare Player One and Player Two")
    assert response.route == Route.DETERMINISTIC
    assert response.story is None
    assert response.tools_executed[0].tool == "phase6_parser"


def test_ambiguous_player_is_surfaced_not_guessed(synthetic_analytics_db):
    synthetic_analytics_db.execute("INSERT INTO players VALUES ('P10', 'Player One', [])")
    agent = Agent(connection=synthetic_analytics_db, provider=None, max_iterations=4)
    response = agent.ask("Compare Player One and Player Two deeply")
    assert response.route == Route.BLOCKED
    assert "ambiguous" in response.answer.lower()


def test_unresolvable_player_is_surfaced(synthetic_analytics_db):
    agent = Agent(connection=synthetic_analytics_db, provider=None, max_iterations=4)
    response = agent.ask("Compare Player One and Zzznotarealplayer deeply")
    assert response.route == Route.BLOCKED
    assert "could not be answered" in response.answer.lower()


def test_match_story_no_context_asks_for_clarification(synthetic_analytics_db):
    agent = Agent(connection=synthetic_analytics_db, provider=None, max_iterations=4)
    response = agent.ask("Tell me the story of this match")
    assert response.route == Route.BLOCKED
    assert "which match" in response.answer.lower()


def test_match_story_followup_reuses_match_context(match_intelligence_db):
    agent = Agent(connection=match_intelligence_db, provider=None, max_iterations=4)
    session = ConversationSession()

    first = agent.ask("What happened in match mi1?", session)
    assert first.route == Route.DETERMINISTIC
    assert session.last_match_id == "mi1"

    second = agent.ask("Tell me the story of this match", session)
    assert second.route == Route.DETERMINISTIC
    assert second.story is not None
    assert second.story.match_story.match_id == "mi1"


def test_ai_route_can_call_story_tool(synthetic_analytics_db):
    script = [
        ProviderResponse(
            tool_calls=(ToolCallRequest(id="1", name="story", arguments={"story_type": "player_comparison", "players": ["Player One", "Player Two"], "role": "batting", "depth": "analysis"}),)
        ),
        ProviderResponse(text="Player One leads across nearly every measured dimension, based on the story tool."),
    ]
    agent = Agent(connection=synthetic_analytics_db, provider=FakeProvider(script), max_iterations=4)
    response = agent.ask("Give me a full breakdown comparing Player One and Player Two with evidence")
    assert response.route == Route.AI
    assert response.tools_executed[0].tool == "story"
    assert response.tools_executed[0].ok is True
    assert response.story is not None
    assert response.warnings == []


def test_ai_route_grounding_flags_unsupported_number_from_story_evidence(synthetic_analytics_db):
    script = [
        ProviderResponse(
            tool_calls=(ToolCallRequest(id="1", name="story", arguments={"story_type": "player_comparison", "players": ["Player One", "Player Two"], "role": "batting"}),)
        ),
        ProviderResponse(text="Player One actually scored 999999 runs, an all-time record."),
    ]
    agent = Agent(connection=synthetic_analytics_db, provider=FakeProvider(script), max_iterations=4)
    response = agent.ask("Give me a dramatic breakdown comparing Player One and Player Two")
    assert response.route == Route.AI
    assert any("999999" in w for w in response.warnings)
